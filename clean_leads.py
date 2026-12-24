#!/usr/bin/env python3
"""Clean a local business lead CSV (Google Maps or directory export) before outreach.

Removes duplicates, normalizes phones and website URLs, checks email syntax,
marks rows that cannot be contacted and writes ready segments.
Standard library only. Nothing leaves your computer.
"""
import argparse
import csv
import json
import os
import re
import sys
import unicodedata
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

NAMES = {
    "name": ("name", "business name", "business", "title", "company", "place name"),
    "phone": ("phone", "phone number", "telephone", "tel", "phone_number", "international phone"),
    "website": ("website", "site", "url", "web", "domain", "website url"),
    "email": ("email", "emails", "e-mail", "email address", "emails found"),
    "city": ("city", "town", "locality"),
    "address": ("address", "full address", "street", "formatted address"),
}

# Query parameters that only track the click and never change the page.
TRACKING = re.compile(r"^(utm_\w+|gclid|gbraid|wbraid|fbclid|msclkid|yclid|dclid|mc_cid|mc_eid|_ga|_gl|igshid|srsltid|ref)$", re.I)

# Many businesses share these hosts, so the host alone does not identify a business.
SHARED_HOSTS = (
    "facebook.com", "instagram.com", "linktr.ee", "yelp.com", "google.com", "business.site",
    "sites.google.com", "wixsite.com", "squarespace.com", "godaddysites.com", "linkedin.com",
    "x.com", "twitter.com", "tiktok.com", "youtube.com", "nextdoor.com", "yellowpages.com",
)

# Addresses that a scraper picks up from page code, not a real inbox.
PLACEHOLDER_DOMAINS = ("example.com", "domain.com", "yourdomain.com", "email.com", "sentry.io", "wixpress.com", "sentry-next.wixpress.com")
PLACEHOLDER_USERS = ("you", "your", "yourname", "name", "email", "user", "username", "test", "john.doe", "johndoe")
FILE_ENDINGS = (".png", ".jpg", ".jpeg", ".gif", ".webp", ".svg", ".js", ".css")

EMAIL = re.compile(r"^[A-Za-z0-9!#$%&'*+/=?^_`{|}~-]+(\.[A-Za-z0-9!#$%&'*+/=?^_`{|}~-]+)*@([A-Za-z0-9]([A-Za-z0-9-]{0,61}[A-Za-z0-9])?\.)+[A-Za-z]{2,24}$")


def phone(text, country="1"):
    """'(512) 555-0134' -> '+15125550134'. Returns '' when it is not a usable number."""
    raw = (text or "").strip()
    if not raw:
        return ""
    raw = re.split(r"\s*(?:ext\.?|x|#)\s*\d+\s*$", raw, flags=re.I)[0]
    digits = re.sub(r"\D", "", raw)
    if raw.startswith("+"):
        pass
    elif digits.startswith("00"):
        digits = digits[2:]
    elif country == "1" and len(digits) == 10:
        digits = "1" + digits
    elif country == "1" and len(digits) == 11 and digits.startswith("1"):
        pass
    elif digits.startswith("0") and country != "1":
        digits = country + digits[1:]
    elif country != "1" and not digits.startswith(country):
        digits = country + digits
    if not 8 <= len(digits) <= 15:
        return ""
    return "+" + digits


def url(text):
    """Lowercase host, https, no tracking parameters, no fragment. Returns '' for blanks."""
    raw = (text or "").strip()
    if not raw or " " in raw or "." not in raw:
        return ""
    if not re.match(r"^[a-z][a-z0-9+.-]*://", raw, re.I):
        raw = "https://" + raw
    parts = urlsplit(raw)
    host = (parts.hostname or "").lower().rstrip(".")
    if not host or "." not in host:
        return ""
    if parts.port:
        host = f"{host}:{parts.port}"
    query = urlencode([(k, v) for k, v in parse_qsl(parts.query, keep_blank_values=True) if not TRACKING.match(k)])
    path = parts.path if parts.path not in ("", "/") else ""
    return urlunsplit(("https" if parts.scheme in ("http", "https") else parts.scheme, host, path, query, ""))


def domain(clean_url):
    """Key for duplicate search: the host without www, or the full URL on shared hosts."""
    if not clean_url:
        return ""
    host = urlsplit(clean_url).hostname or ""
    host = host[4:] if host.startswith("www.") else host
    if any(host == h or host.endswith("." + h) for h in SHARED_HOSTS):
        return clean_url.replace("://www.", "://").rstrip("/").lower()
    return host


def emails(text):
    """Split a cell into addresses and sort them into (good, bad)."""
    good, bad = [], []
    for part in re.split(r"[\s,;|]+", (text or "").strip()):
        part = part.strip("<>()[]\"'.").removeprefix("mailto:")
        if not part:
            continue
        address = part.lower()
        user, _, host = address.partition("@")
        if (not EMAIL.match(address) or address.endswith(FILE_ENDINGS)
                or host in PLACEHOLDER_DOMAINS or user in PLACEHOLDER_USERS or re.search(r"@\d+x\.", address)):
            bad.append(part)
        elif address not in good:
            good.append(address)
    return good, bad


def name_key(name, city):
    """'Joe's Plumbing, LLC' + 'Austin' -> 'joes plumbing|austin'."""
    def fold(text):
        text = unicodedata.normalize("NFKD", text or "").encode("ascii", "ignore").decode().lower()
        text = re.sub(r"['\u2019]", "", text)
        text = re.sub(r"\b(llc|inc|ltd|co|corp|company|the)\b", " ", re.sub(r"[^a-z0-9]+", " ", text))
        return " ".join(text.split())
    n, c = fold(name), fold(city)
    return f"{n}|{c}" if n and c else ""


def load(path):
    with open(path, newline="", encoding="utf-8-sig") as fh:
        reader = csv.DictReader(fh)
        headers = reader.fieldnames or []
        found = {}
        for header in headers:
            for key, names in NAMES.items():
                if header.strip().lower() in names:
                    found.setdefault(key, header)
        if "name" not in found:
            sys.exit("No business name column found. Known names are listed in NAMES at the top of the script.")
        return headers, found, list(reader)


def clean(rows, found, country="1"):
    """Return (kept rows, number of merged duplicates). Each kept row gets clean fields and flags."""
    get = lambda row, key: (row.get(found[key]) or "").strip() if key in found else ""
    items = []
    for row in rows:
        good, bad = emails(get(row, "email"))
        items.append({
            "row": dict(row),
            "name": get(row, "name"),
            "phone": phone(get(row, "phone"), country),
            "website": url(get(row, "website")),
            "emails": good,
            "bad_emails": bad,
            "city": get(row, "city"),
        })

    parent = list(range(len(items)))

    def root(i):
        while parent[i] != i:
            parent[i] = parent[parent[i]]
            i = parent[i]
        return i

    seen = {}
    for i, item in enumerate(items):
        keys = [("d", domain(item["website"])), ("p", item["phone"]), ("n", name_key(item["name"], item["city"]))]
        for key in keys:
            if not key[1]:
                continue
            if key in seen:
                a, b = root(seen[key]), root(i)
                if a != b:
                    parent[max(a, b)] = min(a, b)
            else:
                seen[key] = i

    groups = {}
    for i in range(len(items)):
        groups.setdefault(root(i), []).append(items[i])

    kept = []
    for first in sorted(groups):
        group = groups[first]
        main = group[0]
        for other in group[1:]:
            main["phone"] = main["phone"] or other["phone"]
            main["website"] = main["website"] or other["website"]
            main["emails"] += [e for e in other["emails"] if e not in main["emails"]]
            main["bad_emails"] += other["bad_emails"]
        main["duplicates"] = len(group) - 1
        flags = []
        if not main["website"]:
            flags.append("no_website")
        if not main["phone"]:
            flags.append("no_phone")
        if not main["emails"]:
            flags.append("no_email")
        if main["bad_emails"]:
            flags.append("bad_email")
        main["flags"] = flags
        kept.append(main)
    return kept, len(items) - len(kept)


def segment(item):
    if item["emails"]:
        return "email"
    if item["phone"]:
        return "phone_only"
    return "no_contact"


def output_row(item, found):
    row = dict(item["row"])
    for key in ("phone", "website"):
        if key in found:
            row[found[key]] = item[key]
    if "email" in found:
        row[found["email"]] = "; ".join(item["emails"])
    row["clean_phone"] = item["phone"]
    row["clean_website"] = item["website"]
    row["clean_email"] = item["emails"][0] if item["emails"] else ""
    row["other_emails"] = "; ".join(item["emails"][1:])
    row["rejected_emails"] = "; ".join(item["bad_emails"])
    row["duplicates_merged"] = item["duplicates"]
    row["flags"] = " ".join(item["flags"])
    row["segment"] = segment(item)
    return row


def summary(total, kept, merged):
    count = lambda flag: sum(flag in i["flags"] for i in kept)
    return {
        "rows_in": total,
        "rows_out": len(kept),
        "duplicates_merged": merged,
        "with_email": sum(segment(i) == "email" for i in kept),
        "phone_only": sum(segment(i) == "phone_only" for i in kept),
        "no_contact": sum(segment(i) == "no_contact" for i in kept),
        "no_website": count("no_website"),
        "no_phone": count("no_phone"),
        "rejected_emails": sum(len(i["bad_emails"]) for i in kept),
    }


def write(path, headers, rows):
    with open(path, "w", newline="", encoding="utf-8") as fh:
        writer = csv.DictWriter(fh, fieldnames=headers, extrasaction="ignore")
        writer.writeheader()
        writer.writerows(rows)


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("csv", help="lead export in CSV")
    p.add_argument("--out", default="clean", help="folder for the output files (default: clean)")
    p.add_argument("--country", default="1", help="calling code for numbers without one (default: 1, US and Canada)")
    p.add_argument("--json", action="store_true", help="print the summary as JSON")
    args = p.parse_args(argv)

    headers, found, rows = load(args.csv)
    kept, merged = clean(rows, found, args.country.lstrip("+"))
    out_rows = [output_row(i, found) for i in kept]
    extra = ["clean_phone", "clean_website", "clean_email", "other_emails", "rejected_emails", "duplicates_merged", "flags", "segment"]
    columns = headers + [c for c in extra if c not in headers]

    os.makedirs(args.out, exist_ok=True)
    write(os.path.join(args.out, "all.csv"), columns, out_rows)
    for name in ("email", "phone_only", "no_contact"):
        write(os.path.join(args.out, f"{name}.csv"), columns, [r for r in out_rows if r["segment"] == name])
    report = summary(len(rows), kept, merged)

    if args.json:
        print(json.dumps(report, indent=2))
    else:
        print(f"{report['rows_in']} rows in, {report['rows_out']} after merging {report['duplicates_merged']} duplicate(s)")
        print(f"  with a valid email: {report['with_email']}")
        print(f"  phone only:         {report['phone_only']}")
        print(f"  no way to contact:  {report['no_contact']}")
        print(f"  no website: {report['no_website']}, no phone: {report['no_phone']}, rejected emails: {report['rejected_emails']}")
        print(f"Files written to {args.out}/: all.csv, email.csv, phone_only.csv, no_contact.csv")
    return 0


if __name__ == "__main__":
    sys.exit(main())
