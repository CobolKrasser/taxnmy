# Taxonomy changelog

Changes to the TAXNMY taxonomy: the schemas in `schema/` for products and publishers. Both schemas
carry the same version, in the field `version`.

The version follows [Semantic Versioning](https://semver.org/):

- **major**: a change that can make existing files or existing readers invalid, such as a field that
  is removed, renamed or becomes required, or a kind that is removed;
- **minor**: an addition that existing files and readers can ignore, such as a new optional field or
  a new kind;
- **patch**: a change that does not change which files are valid, such as a description.

## 5.0.0 — 2026-12-23

- Model: the field `mark` is removed and `name` is required: the whole name of the model as the source
  writes it, without the brand. A file with `mark` is no longer valid. In every existing file the line
  `mark` is taken out; nothing else in them changes.
- Model: the address brand/product/model follows from `name` (README, Models): the name as a key part,
  without the brand and then without the product part of the key at its start. Most addresses stay as
  they are; others change, such as `mozilla/firefox/android` to `mozilla/firefox/for-android`. The keys
  and aliases do not change.
- Part: the address brand/product#part leaves out the brand at the start of the name, as the name of the
  part as a key does: SAP Kernel of `sap/netweaver` is `sap/netweaver#kernel`. No file carries `parts` yet.

## 4.6.0 — 2026-12-23

- Product: a new optional field `parts`: the pieces that get no updates of their own and are updated
  with the product, each with `name` and `source`, and optional `aliases`, its earlier keys. A part is
  no product and no alias. It is designated as brand/product#part (README, Parts). The earlier key of a
  part stands at the part and not in the `aliases` of the product (TK3): a reader that looks up keys
  reads both, and the name of the part as a key.
- Product: a new optional field `parent`: the product this product runs on, with `key` and `source`, in
  the form of the parent of a publisher (README, Children).
- Product and model: a new optional field `alias_sources`: a list of `alias` and `source`, the pages per
  alias. An alias may stand there more than once, each time with another page.
- Model: a new optional field `publisher`, only where it is another than the publisher of the product
  (TP5).
- Minor: every existing file stays valid and unchanged; no file carries one of these fields yet.

## 4.5.0 — 2026-12-16

- Product: a new optional field `models` (TP3): two or more models, each with `mark` (what sets it
  apart, as the publisher writes it) and its own `versions`, and optional `name`, `source`,
  `second_source`, `identifiers`, `aliases`, and `archived` or `resumed`. A product with one model
  has no `models`; every existing file stays valid. A model is designated as brand/product/model
  (README, Models). An earlier key of a model stands in the aliases of the product and of the model.

## 4.4.0 — 2026-12-08

- Product: a new kind of identifier, `cve` (TAX-95): the name of vendor and product as a CVE record
  writes it in `affected`, with `vendor` and `product` and that record as `source`. A name that
  names several products, such as "iOS and iPadOS", stands as this identifier on each product it
  names. Like every identifier, the same `cve` on another product is a signal for the referee
  (TK4), not a duplicate; the lint gives a signal, never an error. An alias still points to one
  product (TK3).
- The gate finds vendor and product each as a whole string in the record (TE1).
- Minor: every existing file stays valid; only the products named by a list name of the second CVE
  round carry the new identifier (`referee/import/cve-2026-12-04-lists.csv`).

## 4.3.0 — 2026-12-04

- Publisher: a new optional field `parent`: the publisher of which this publisher is a part, such
  as the company that bought it. It holds `key`, the key of a publisher in TAXNMY, and `source`, a
  page that shows the bond (TE1). One parent at most. The parent records no list of its parts; that
  list follows from the field. The lint refuses a parent without a file in `publishers/`, and a cycle
  (a publisher that comes back to itself through its parents).
- The field records the bond and nothing more. A product stays with the publisher that publishes its
  updates (TP5). A fill round does not take a product at the parent and a product at a part of it for
  one product: a brand can carry devices of its own under the same short name as its parent's.
- Product: a new optional field `second_source`: a second page where the name and kind of the
  product can be read, such as the page of the publisher next to the page of the fill source. The
  two sources are equal; neither ranks above the other. When a source is found, the source that
  stands stays and the found one is added. The lint refuses a second source that is the same page as
  `source`; a change that adds a second source and replaces `source` is rejected (TV5).
- Minor: every existing file stays valid and unchanged; no file carries either field yet.

## 4.2.0 — 2026-12-03

- Product: a new optional field `versions.regions` (TAX-80): the regions for which the publisher
  itself says they get updates of their own. Each region has `name`, as the source writes it, and
  `source`, a page of the publisher on which it says so; one page that names several regions is the
  source of each of them. A regional edition of a model stays one product (TP3); its region is
  recorded with it.
- A region stands next to `versions.source` or `versions.updates`, not next to `assumed: true`. The
  lint refuses a region without a name or a source, a region whose source is not on a domain of the
  publisher (or of the brand), the same region twice, and a region next to updates assumed.
- Minor: every existing file stays valid and unchanged; no file carries a region yet.

## 4.1.1 — 2026-12-03

- Publisher: the description of `name` follows TP5, which now says "without its legal form"
  (TAX-85): `Synology`, not `Synology Inc.`. The lint gives a signal on a new or changed publisher
  whose name ends in a legal form. Patch: which files are valid does not change.

## 4.1.0 — 2026-12-03

- Product: a new optional field `brand` (TAX-81): the key of the brand a product is sold under, where
  it is another name than the publisher's. The publisher stays whoever publishes the updates (TP5);
  the key starts with the brand (TK2). A brand is a file in `publishers/`, like a publisher: there is
  no second kind of file. The lint refuses a `brand` without a file, a `brand` equal to `publisher`,
  and a key that does not start with the brand.
- Minor: every existing file stays valid and unchanged; a product without `brand` has its publisher
  as its brand.

## 4.0.0 — 2026-12-01

- Product: `versions` takes a third form (rule 6 of the fill, TAX-74): `assumed: true` with `listed`,
  the page of the fill source that lists the device. A device that the first fill takes in from a
  fill source that names no versions of it, but of a kind that lets one assume it gets updates (the
  Matter ledger, Zigbee2MQTT, OpenWrt, LineageOS, the Connect IQ list of Garmin), carries it: its
  updates are assumed and not yet confirmed. A reader sees it without opening a source.
- A product without a source of the versions is valid only with that note and its page; the lint
  refuses a product with neither. The note goes when a source of the versions is found: an ordinary
  change replaces `assumed` and `listed` with `source`. The lint refuses a product that carries both.
- Only a device carries the note (`kind: device`); the lint refuses it on another kind.
- Product: a new kind of identifier (TAX-74). `matter`: the vendor ID and the product ID of a Matter
  device, as the Distributed Compliance Ledger of the CSA names it, in hexadecimal, such as
  `117C:8E07`. It has a `source`, like every identifier. The same number on two products is a signal
  (TK4), as for every identifier.
- Major: every existing file stays valid and unchanged, but a reader that reads `versions.source` or
  `versions.published` now also meets `versions.assumed`.

## 3.2.0 — 2026-11-30

- Product: a new kind of identifier (TAX-69). `ordernumber`: the number under which the manufacturer
  sells the device, as the manufacturer gives it itself (`model_numbers` or `skus` in its own CSAF
  advisory, or in the reissue by CISA), such as `6GK5308-2FM10-2AA3`. It has a `source`, like every
  identifier. A serial number is no order number.
- The schema refuses a value that is a pattern (a wildcard `*` or `?`, or a lower-case `x` in the place
  of a character beside a digit or a capital, such as `BMXP34*`, `AP44xx` or `47xi`), an empty value, and a value that is not one number
  (spaces, brackets, or no digit).
- An order number is on the product, never on an alias. The same order number on two products is a
  signal (TK4), as for every identifier.
- Existing files stay valid; readers that do not know the kind can ignore it.

## 3.1.0 — 2026-11-27

- Product: two new kinds of identifier (TAX-68). `lvfs`: a GUID that a device reports itself to
  fwupd, as LVFS names it at the device, in lower case. `endoflife`: the name of a page of
  endoflife.date that describes this one product, as the API of endoflife.date names it. Each has a
  `source`, like every identifier. The schema refuses a value that does not have the form of its kind.
- A page of endoflife.date that lists the models of a line of devices names no product: its name is
  not an identifier of any of them.
- Existing files stay valid; readers that do not know the kinds can ignore them.

## 3.0.0 — 2026-11-25

- Product: `versions` takes one of two forms (rule TP1, TAX-67). Either `source`, the page where the
  versions are published, as before; or `published: false` with `updates`, the page where the
  publisher says itself that the product gets updates, for a product of which the publisher
  publishes no versions. `published: false` marks such a product, so a reader sees it without
  opening a source. A file holds exactly one of the two forms; the lint refuses a product with
  neither.
- When the publisher later publishes the versions, an ordinary change replaces `published` and
  `updates` with `source`.
- How a product is updated (over the air, by the driver, at a dealer) is not recorded: there is no
  field for it (decision of the product owner, 25 November 2026).
- Major: every existing file stays valid and unchanged, but `versions.source` is no longer present in
  every file, so a reader that expects it must read `versions.published` first.

## 2.1.0 — 2026-11-20

- Product: two new optional fields, `archived` and `resumed`, each with the `source` of the
  publisher that shows the change (rule TP10). `archived`: the publisher has ended the product; it
  gets no more updates. `resumed`: the publisher took an archived product up again. A file holds at
  most one of the two.
- Only a change that proposes it sets either field; nothing in TAXNMY archives a product by
  itself. An archived product keeps its key and its aliases.
- Existing files stay valid; readers that do not know the fields can ignore them.

## 2.0.0 — 2026-11-18

- Every source (`source`, `versions.source`, the `source` of an identifier, `machine_sources`,
  `second_source`) is `https` only; `http` is no longer accepted. The lint also refuses a source
  whose host is an IP address, `localhost` or a name inside a network, such as `.local` or
  `.internal` (rule TE1).
- `name` of a product and of a publisher: at most 100 characters; `aliases`: at most 130 characters
  each. Neither may hold a control character or `<` or `>`: a value from TAXNMY is plain text.
- Major, because files that were valid can become invalid. No file in TAXNMY is: on 18 November
  no source used `http`, an IP address or an internal name, the longest name had 45 characters,
  and no name or alias held one of the characters now refused.

## 1.3.0 — 2026-11-17

- Publisher: a new optional field `second_source`, a page the publisher does not write itself that
  names its domain (rule TV4). A new publisher is taken in without one; when it is given, it is
  recorded with the publisher, and code checks that it is not on the publisher's domain and that
  it names that domain.
- Existing publisher files stay valid; readers that do not know the field can ignore it.

## 1.2.0 — 2026-11-13

- Publisher: a new optional field `machine_sources`, a list of the sources the publisher makes for
  machines (an update catalog, AppStream metadata or CSAF provider metadata). Each entry has a
  `url`, a `format` and a `source`: the page of the publisher that names it.
- Existing publisher files stay valid; readers that do not know the field can ignore it.

## 1.1.0 — 2026-11-12

- Identifiers: two new codes, `winget` (a winget package identifier) and `homebrew` (a Homebrew
  cask or formula token), each with its own `source`. Package URL has no type for either.
- Like a purl, each points to one package and so to one update stream: a match on another product
  is a duplicate (TK3).

## 1.0.0 — 2026-11-12

First version.

- Product: `key`, `publisher`, `name`, `kind`, `source`, `versions.source`, `identifiers` and
  `aliases`.
- Kinds: `device`, `operating-system` and `software`.
- Identifiers: `cpe`, `purl` or `gtin`, one per entry, each with its own `source`.
- Publisher: `key`, `name`, `source` and `aliases`.
- No fields other than these are accepted.
