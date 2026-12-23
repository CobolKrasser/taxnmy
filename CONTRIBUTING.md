# Contributing to TAXNMY

You propose a product by opening a pull request that adds or changes data files. Every pull request
is checked by the lint (rules TE1, TK2 and TK3), and then by the referee: code first, and an AI for what code
cannot settle (rules TP1, TP3, TP5, TK2 and TE1). Rules TV1–TV6 guard against names and sources that imitate existing ones.
The rules are described in the [README](README.md#the-referee).

The referee leaves a comment on the pull request with one line per file: *accept*, *reject* (with
the rule), *alias* (an existing product written in another way) or *parked* (with the rule and the
reason). Parked means not taken in now; the comment says what it waits for:

- *event*: a source could not be read, or a ceiling left it unjudged. It is judged again weekly;
  nothing to do for you.
- *better-proposal*: the sources were read and do not show what they must. Improve the source or
  the proposal and propose it again.
- *decision*: it looks like an existing name or domain (TV3), or changes a code of an existing
  product (TV5). A person decides, once per publisher.

A parked proposal waits on the parking list `referee/parked.yaml` and lapses after its term (90
days; 30 for a decision). Nothing stays against it: you may propose it again. A pull request from a
fork is judged by code only; what code cannot settle is parked. How it works:
[referee/README.md](referee/README.md#the-referee-on-a-pull-request).

## Structure

- **One file per publisher:** `publishers/<publisher>.yaml`
- **One file per product:** `products/<brand>/<product>.yaml`. The brand is the publisher, unless
  the product carries another brand (`brand`).

The file name is the key. `products/synology/ds224-plus.yaml` holds the product
`synology/ds224-plus`, and `publishers/synology.yaml` holds the publisher `synology`.

Both files are checked against the JSON schemas in `schema/`. Field names are in English.

### A publisher file

```yaml
key: synology
name: Synology                       # the name by TP5: Synology, not Synology Inc.
source: https://www.synology.com/    # where the publisher uses this name
# parent:                            # optional: the publisher this one is a part of
#   key: ...                         # the key of a file in publishers/
#   source: https://...              # a page that shows the bond
aliases: []
```

### A product file

```yaml
key: synology/ds224-plus
publisher: synology                  # the key of a file in publishers/
# brand: ...                         # optional: the key of a file in publishers/, only where the
                                     # product carries another brand than the publisher's; the key starts with it
name: DS224+                         # the name as the source writes it
kind: device                         # device | operating-system | software
source: https://www.synology.com/en-global/products/DS224+
# second_source: https://...         # optional: a second page with the name and kind; the first stays
versions:
  source: https://www.synology.com/en-global/releaseNote/DSM
identifiers:                         # optional; each code with its own source
  - cpe: cpe:2.3:h:example:example
    source: https://...
  - purl: pkg:generic/example
    source: https://...
  - gtin: "0123456789012"
    source: https://...
  - winget: Example.App
    source: https://github.com/microsoft/winget-pkgs/tree/master/manifests/e/Example/App
  - homebrew: example
    source: https://formulae.brew.sh/cask/example
  - lvfs: 84a777b5-f450-5bef-9493-3ef15a2ebe88
    source: https://fwupd.org/lvfs/devices/com.example.device.firmware
  - endoflife: example
    source: https://endoflife.date/example
  - ordernumber: 6GK5308-2FM10-2AA3
    source: https://example.com/csaf/ssa-000000.json
  - cve:
      vendor: Example
      product: Example and Example Pro
    source: https://raw.githubusercontent.com/CVEProject/cvelistV5/main/cves/2025/0xxx/CVE-2025-0001.json
aliases: []
# alias_sources:                     # optional: pages per alias of this product; an alias may stand here
#   - alias: ...                     # more than once, each time with another page
#     source: https://...
# parent:                            # optional: the product this one runs on, when it gets its own updates
#   key: ...                         # the key of a file in products/
#   source: https://...              # a page that shows the bond
# parts:                             # optional: pieces that are updated with the product; see Parts in the README
#   - name: Message Server           # the name as the source writes it; designated as brand/product#message-server
#     source: https://...
#     aliases: []                    # earlier keys of this part; not in the product's aliases
# models:                            # optional, two or more (TP3); see Models in the README
#   - mark: Android                  # what sets the model apart, as the publisher writes it
#     name: Firefox for Android      # optional: the whole name as the source writes it
#     publisher: ...                 # optional: only where it is another than the product's publisher
#     source: https://...            # required for software and operating systems
#     versions:
#       source: https://...          # its own versions source
#     identifiers: []                # codes of this one model
#     aliases: [mozilla/firefox-for-android]   # earlier keys; each also in the product's aliases
#     alias_sources: []              # optional: pages per alias of this model
```

- `source` is the page where the name and kind of the product can be read.
- `versions.source` is the page where the versions of the product are published.
- When the publisher publishes no versions but says itself that the product gets updates (TP1), write
  `versions:` with `published: false` and `updates:`, the page where the publisher says so, instead of
  `source`. A file holds one of the two forms.
- Each identifier holds exactly one code (`cpe`, `purl`, `gtin`, `winget`, `homebrew`, `lvfs`, `endoflife`, `ordernumber`, `matter` or `cve`) and a `source`.
- A `cve` is the name of vendor and product as a CVE record writes it, with that record as its source. A
  name that names several products stands on each of them.
- An `ordernumber` is one number of the manufacturer itself, never a pattern such as `BMXP34*` and never
  a serial number.
- A GTIN is written in quotes, so leading zeros are kept.
- `parent` is optional (TP8). It is for a product that runs only on one other product, such as a plug-in.
  Software does not need to name the operating system it runs on.
- `parts` holds what gets no updates of its own and is updated with the product. With updates of its own it
  is a product, with this one as its `parent`.
- A page in `alias_sources` stands where the alias stands: at the model for an alias of a model.

## How to propose a product

1. **Check that it does not exist yet.** Search `products/` for the key, the aliases and the codes.
2. **Check whether it is a product or a model of one (TP3):** an edition with its own update
   stream, or that can be affected by a vulnerability on its own, of a product that is already in
   TAXNMY, is a model of that product (README, Models). A colour, region or packaging variant is
   neither: it is an alias. A piece that is updated with a product is a part of it (README, Parts).
3. **Find the publisher:** whoever publishes the updates. Add `publishers/<publisher>.yaml` if the
   file does not exist yet. A new publisher is taken in on its own evidence: its own site, where
   the product is to be had or where its versions are published (rule TV4). If another page names
   the publisher's domain, such as an app store, a package registry, a public project or a
   register, you may add it as a second source:

   ```yaml
   second_source: https://store.example.net/apps/<product>   # optional; not on the publisher's own site
   ```

   It is optional. A second source that is on the publisher's own domain, cannot be read, or does
   not name the publisher's domain makes the proposal fail; leave the field out rather than guess.
4. **Write the key** with the writing rule from the README, from the names as the source writes
   them. Do not shorten, translate or invent a name. If a name is longer than 40 characters, check
   that it is a name and not a description.
5. **Add the product file**, with a source URL for every value. Leave out any value you cannot
   source.
6. **Run the lint:**

   ```bash
   python3 -m venv .venv && .venv/bin/pip install -r requirements.txt
   .venv/bin/python tools/lint.py
   ```

7. **Open a pull request.** Describe the product in one sentence and link the sources.

## What the lint reports

Each finding names the file, the line and the rule:

```
products/example/bad.yaml:5: TE1: 'kind' is a required property
```

- An **error** rejects the pull request.
- A **signal** (a CPE or GTIN that another product also has, or a key with the same words as another key or alias of the same publisher in another order) does not reject it. The referee
  decides with TP3 whether it is a product of its own.
- A **TP3 signal** (a region in the name of a new or changed product, such as "(EU)" or "China", or an
  alias that is its key or another alias with a version, such as `-sp1` or `-8u312`) does not reject it
  either. A regional edition of a model is an alias of the model, and a version is no alias at all.
- A **TP5 signal** on a publisher alias that is one common word and no word of the publisher's name
  (such as `duet` on Kairos) does not reject it either. Such a word is often the name of a product, and
  the next publisher of that name would land there; a person judges whether it is a name of the party.
- A **TV3 signal** (a key or a domain one or two characters from an existing one, or the same once
  characters that look alike are read as one) does not reject it either, but the proposal is parked
  for a person. So is a change that replaces a code of an existing product (TV5).
- A change that **replaces the brand** of an existing product is rejected (TV5); propose the
  product again. A change that replaces only the publisher stands on the evidence of the new
  publisher: a page on the new publisher's domain, read now, names the brand. A source moves to another domain only if the old source points there: it
  redirects to the new domain, or its text names it. Otherwise the change is rejected. A source that
  moves within the domain of the publisher is allowed. A source that is gone: a maintainer takes the
  product out (TK3), and it is proposed again.
- A change that **adds a second source** to an existing product keeps its `source`: the found page
  is added as `second_source`, and the source that stands stays. A change that does both is
  rejected (TV5).

## Changing the schema

The schemas in `schema/` are the taxonomy of TAXNMY, and they carry a version (the field `version`).
A pull request that changes a schema also raises that version in both schemas, and adds an entry to
[CHANGELOG.md](CHANGELOG.md):

- **major** when existing files or readers can become invalid;
- **minor** for an addition that existing files and readers can ignore;
- **patch** for a change that does not change which files are valid.

The tests check that both schemas carry the same version, and that the newest CHANGELOG entry
matches it.

## Renaming

A key never changes and is never reused. When a product is renamed, add a new product file and move
the old key to `aliases` of the new one.

## Licence

By contributing data you agree that it is published under [CC BY 4.0](LICENSE).
By contributing code you agree that it is published under the [MIT licence](LICENSE-CODE).
