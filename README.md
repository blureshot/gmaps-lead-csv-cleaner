# gmaps-lead-csv-cleaner

A lead list exported from Google Maps or a local directory is rarely ready to send. The same business shows up twice with the phone written two ways, website links carry `?utm_source=gmb`, and the email column holds things like `logo@2x.png` or `user@domain.com` that a scraper picked up from page code.

This script cleans that file before it goes into a CRM or a mail tool. It is one Python file with no dependencies, and it runs on your computer.

## Use it

Python 3.9 or newer.

```
python3 clean_leads.py sample.csv --out clean
```

```
12 rows in, 10 after merging 2 duplicate(s)
  with a valid email: 5
  phone only:         3
  no way to contact:  2
  no website: 2, no phone: 2, rejected emails: 3
Files written to clean/: all.csv, email.csv, phone_only.csv, no_contact.csv
```

- `all.csv`: every business once, with clean columns added.
- `email.csv`: rows with at least one valid email, for an email campaign.
- `phone_only.csv`: no valid email but a phone, for a call list.
- `no_contact.csv`: neither. Check these by hand or drop them.

Add `--json` to get the summary as JSON for a script.

## What it does

- **Phones** become `+15125550134`. `(512) 555-0134`, `512.555.0134`, `+1 512-555-0134` and `ext. 4` all give the same number. Numbers that are too short are cleared. For lists outside the US and Canada pass the calling code: `--country 44`.
- **Websites** get `https://`, a lowercase host, and lose tracking parameters (`utm_*`, `gclid`, `fbclid`, `msclkid` and others in `TRACKING`) and `#fragments`. Other query parameters stay.
- **Emails** are split when a cell has several, lowercased and checked for syntax. Image file names, `@domain.com`, `@example.com`, `user@` and similar placeholders go to `rejected_emails`. The first valid one is `clean_email`, the rest `other_emails`.
- **Duplicates** are rows that share a website domain, a phone, or a name and city (`Joe's Plumbing, LLC` and `joes plumbing` in the same city match). A chain counts too: if A and B share a phone and B and C share a domain, all three are one business. The first row is kept and missing fields are filled from the others.
- **Flags** in the `flags` column: `no_website`, `no_phone`, `no_email`, `bad_email`.

Facebook, Instagram, Yelp, Linktree and other shared hosts are not used as a duplicate key on their own, since many businesses link there. The full page URL is compared instead. The list is `SHARED_HOSTS`.

Your original columns stay in place. Phone, website and email columns are overwritten with the clean values, and the new columns are added at the end.

## What it does not do

- It does not check that a mailbox exists. A valid syntax means the address can be sent to, not that someone reads it. Use an email verifier for that.
- It does not look anything up online. Nothing is sent anywhere.
- Two branches of the same company with different phones, sites and cities stay as two rows, which is usually what you want.

## Column names

Common header names are recognized (`name`, `title`, `business name`, `phone`, `website`, `url`, `email`, `emails`, `city` and others). The list is `NAMES` at the top of the script. Only a name column is required.

## Tests

```
python3 -m unittest
```

## About

The sample is a made-up list of plumbers in Austin, TX, laid out like an export from [EasyMapLeads](https://easymapleads.com/), a Google Maps business lead extractor with CSV and Excel export. We run it, and this script works on a CSV from any source.

MIT license.
