# TAXNMY

**TAXNMY gives every product that can receive updates — a device, an operating system or
software — one open, readable key, and links that key to the codes others already use for it.**

TAXNMY does not replace CPE, purl or GTIN. It links them.

```
synology/ds224-plus
the-php-group/php@8.3.14
```

## The rules and the terms

- [REQUIREMENTS.md](REQUIREMENTS.md): every rule of TAXNMY, numbered by series (TP product, TK key
  and identifiers, TE evidence, TR referee, TV protection against intent, TG governance).
- [GLOSSARY.md](GLOSSARY.md): what each term means, with the name the schema and the code use.

This README describes how TAXNMY is built up. Where it names a rule, the rule itself is in
REQUIREMENTS.md.

## How it works

### The key

A key has the form `brand/product@version` (TK2). The brand is the publisher, unless the product
carries another brand. `brand/product` identifies a product and is the key stored in the data; `@version` is optional and points to one version, as with purl. A
key never changes (TK3); an earlier or other name becomes an alias.

### The writing rule

Every part of a key is derived from the name as the source writes it:

1. Accented letters become plain letters (`Brötje` becomes `brotje`), and everything becomes
   lower case.
2. Four characters that carry meaning become a word: `+` becomes `plus`, `#` becomes `sharp`, `&`
   becomes `and`, and `@` becomes `at`.
3. Every other character, including a space, becomes `-`. A run of dashes becomes one dash, and a
   dash at the start or end is dropped.
4. **Publisher only:** a legal form at the end is dropped (`Inc.`, `GmbH`, `B.V.`, `& Cie. KG`, `d.o.o.`,
   …). `Synology Inc.` and `Synology` are one publisher. The legal form is dropped before step 2.
   The key also drops `Company` and `Co.`; the name keeps them (TAX-88).
5. **Version only:** spaces become `-`; `.`, `+` and `_` stay. Step 2 does not apply.
6. **Product only:** when the product part starts with the whole publisher part, those words are
   dropped: `Adobe Acrobat` by Adobe becomes `adobe/acrobat`. When nothing is left, the part stays
   (`dapr/dapr`). The long form, `adobe/adobe-acrobat`, is an alias of the product (TAX-54).

Examples:

| publisher, product, version | key |
| --- | --- |
| Synology Inc., DS224+ | `synology/ds224-plus` |
| AVM GmbH, FRITZ!Box 7590 AX | `avm/fritz-box-7590-ax` |
| Microsoft, C# | `microsoft/c-sharp` |
| Adobe, Adobe Acrobat | `adobe/acrobat` |
| Miele & Cie. KG, Dialogoven DO 7860 | `miele/dialogoven-do-7860` |
| Synology, DS224+, 7.2.1-69057 Update 5 | `synology/ds224-plus@7.2.1-69057-update-5` |

A trademark sign (`™`, `®`, or spelled out as `(TM)` or `(R)`) is no part of a name: a name is written
without it (`Thunderbolt Share`, not `Thunderbolt™ Share`), and the lint reports a name that holds one.
The writing rule reads a sign as a space, so it never becomes `tm` in a key: `Thunderbolt™ Share` by
Intel becomes `intel/thunderbolt-share`.

Names use the Latin script. Names in other scripts are not accepted at this stage.

Each part of the key is at most 64 characters.

### Products

A product (TP1) carries the names as a source writes them: the publisher, the product and, where it
is another name than the publisher's, the brand (`brand`). It is one of three kinds (TP2):

| kind | meaning |
| --- | --- |
| `device` | a physical product that carries firmware |
| `operating-system` | an operating system, including replaceable firmware that runs on devices of others |
| `software` | software |

A product carries one or more models (TP3); see [Models](#models). A router sold in an EU and a US
edition with the same firmware is one product with two GTINs.

A product names the page where its name and kind can be read in `source`, and may name a second
such page in `second_source`. A product that came in through a fill source carries the page of the
fill source as its source; when the page of the publisher is found later, the normal way (through
the referee), it is added as the second source, and the page of the fill source stays. The two
fields mean the same: each is a page where the name and kind of the product can be read. Neither
ranks above the other, and neither says who wrote the page. A product with one source is valid. The
lint refuses a second source that is the same page as `source`, and checks both addresses as it
checks every source; a change that adds a second source and also replaces `source` is rejected
(TV5).

### Publishers

The publisher (TP5) has a file of its own. A publisher file may list its machine-readable sources
(`machine_sources`, TE7): an update catalog, AppStream metadata or CSAF provider metadata, each
with the page of the publisher that names it. A second source, when there is one, is recorded in
`second_source` (TV4).

A publisher that is a part of another publisher in TAXNMY, such as a company that another bought,
may record that parent in `parent`: the key of the parent (`parent.key`) and a page that shows the
bond (`parent.source`, TE1). A publisher has one parent at most, and the field is optional: a
publisher without it is valid. What the field means and what it does not:

- It says *of whom* a publisher is a part. The parent records no list of its parts: that list
  follows from the field, so the bond stands in one place.
- It records the bond and nothing more. A product stays with the publisher that publishes its
  updates (TP5); the parent does not take it over.
- It does not make two products one. A fill round does not take a product at the parent and a
  product at a part of it for the same product because their keys end alike: a brand can carry
  devices of its own under the same short name as its parent's. Whether two such products are one
  is judged per product, as for any proposal (TP3).
- It is not an alias. A part of a company without a publisher file of its own in TAXNMY, a team or an
  earlier name, is an alias of the publisher (TK3).
- It is not the parent of a product: that is the product it runs on, in the field `parent` of the product
  (see [Children](#children)).

The lint refuses a parent that has no file in `publishers/`, and a cycle: a publisher that comes
back to itself through its parents. TAXNMY fills the field where a fill round or a proposal needs it,
not for every publisher at once.

The name of a publisher follows TP5: `Synology`, not `Synology Inc.` or the name of its legal
entity or a line of copyright; those become an alias (TK3). Its key is that name with the writing
rule. A round that brings a publisher from a source looks it up first on key and alias, so that a
legal name that is an alias leads to the publisher and makes no second one. The lint gives a signal
(TP5) on a new or changed publisher whose name holds a sentence of law ("or its subsidiaries",
"Copyright (c)", "d.b.a.", "formerly", a year in front), whose name ends in a legal form of step 4
(not on `Company` or `Co.`, words of the name: `Oxide Computer Company`),
or that comes from winget and whose key starts with the first part of the winget id of its product
and is longer. A signal asks a person for a judgement; it does not reject.

The name of a product stands without the brand of its publisher at its start (rule 8 of the fill,
TAX-101): `iPad`, `Watch Series 10`, `Teams`, `MELSEC iQ-R Series`. The publisher stands next to the
name and in the key, so whoever shows the name shows the publisher with it. The brand is found as step 6
of the writing rule finds it: the first words of the name whose key part is the brand of the key or the
publisher (`Mitsubishi Electric`, `Intel®`, `balena` in `balena-cli`). The key does not change with the
name (TK3), and the long form stays an alias. Every fill round writes the name this way. When nothing is
left without the brand (`Google` of `google/google`), a reader judges at the fill whether it is a product
(TP1); without evidence it is not in TAXNMY. The lint refuses a new or changed product name that starts
with the brand while something is left (TK2), and gives a signal on a name that is only the brand. A name
that a change leaves as it was is not judged again (`--base`).

### Versions

A product file names the source of its versions (`versions.source`). How a version is built up is
observed per product, with its source (TP4).

A product of which the publisher publishes no versions, but says itself that it gets updates, is a
product too (TP1, TAX-67): a vehicle that only gets updates over the air, for example. Its file holds
`versions.published: false`, so a reader sees it without opening a source, and `versions.updates`, the
page where the publisher says so. When the publisher later publishes the versions, a change replaces
both with `versions.source`. How a product is updated (over the air, by the driver, at a dealer) is not
recorded.

A device that the first fill took in from a fill source that names no versions of it, because the kind
of source lets one assume that it gets updates, carries the note that its updates are assumed (rule 6
of the fill, TAX-74): `versions.assumed: true`, with `versions.listed`, the page of the fill source that
lists it. Its updates are assumed, not confirmed. When a source of the versions is found, a change
replaces both with `versions.source`. Only the first fill by the maintainer sets the note; a proposal
from outside falls under TP1 as it stands.

A regional edition of a model is not a model of its own, also when it gets updates of its own
(TP3, TAX-80). When the publisher itself says that a region gets updates of its own, the product
records it in `versions.regions`: per region its name as the source writes it (such as EEA or
Global), and the page of the publisher that says so. One page that names several regions is the
source of each of them. A region stands only next to `versions.source` or `versions.updates`; with
updates assumed there is none. The lint refuses a region without a name or a source, a region
whose source is not on a domain of the publisher (or of the brand the product carries), and a
region next to updates assumed.

### Models

A product is the name its user calls it by; a model is an edition of it with an update stream of its
own, or that can be affected by a vulnerability on its own (TP3). Firefox is a product; Firefox for
Android and Firefox ESR are models of it. iPad is a product; iPad (10th generation) is a model of it.
An edition that differs only in colour, memory, storage or region is a variant: its name is an alias.

A product with one model has no models field: its file stays as it is. A product with two or more
models lists them in `models`. Each model has:

- `name`: the whole name of the model as the source writes it, without the brand (`iPhone 16 Pro`,
  `Firefox for Android`);
- `versions`: its own versions source, in the same forms as the versions of a product (without
  `regions`);
- optional `publisher`, the key of the publisher of this model, only where that is another than the
  publisher of the product (TP5): a line sold by one publisher of which another publishes the updates
  of one model;
- optional `alias_sources`, the pages per alias of the model (see [Aliases](#aliases));
- optional `source` and `second_source` (the page where that name can be read: required for a model of
  software or of an operating system; a model of a device without it has the source of its product),
  `identifiers`, `aliases`, and `archived` or `resumed`.

The `versions` and `identifiers` of the product itself hold for the product as a whole, or for the
edition that carries the bare name (the desktop of Firefox). An identifier that a source uses for
the whole product stands at the product; an identifier of one model stands at that model (TK4).

**Designating a model.** A model is designated by the key of its product and the key part of its
name, joined by a slash. The key part is the name written with the writing rule for a product part, so
without the brand at its start (step 6). When it then starts with the product part of the key, with a
dash after it, that product part falls away too:

| model | product | designated as |
| --- | --- | --- |
| iPhone 16 Pro | `apple/iphone` | `apple/iphone/16-pro` |
| iPad (10th generation), version 18.1 | `apple/ipad` | `apple/ipad/10th-generation@18.1` |
| Firefox for Android | `mozilla/firefox` | `mozilla/firefox/for-android` |
| Galaxy S20 FE | `samsung/galaxy-s` | `samsung/galaxy-s/galaxy-s20-fe` |
| Edge+ (2023) | `motorola/edge` | `motorola/edge/plus-2023` |
| Ulefone_S1 | `ulefone/s` | `ulefone/s/s1` |

**An earlier key of a model** stands in the `aliases` of the product and in the `aliases` of the
model. A lookup of `mozilla/firefox-for-android` finds the product `mozilla/firefox` and its model
Firefox for Android; every fill round that looks up keys and aliases finds the product, and writes no
product of its own for that key. `python tools/models.py resolve NAME` shows where a key, an alias or a
model address leads.

The lint refuses a model without its own versions source, a model name without letters or
digits, two models of one product with the same address, a model of software or of an operating system
without `source`, an alias of a model that is no alias of its product, an alias that points to two
models, a publisher of a model that has no file in `publishers/` or is the publisher of the product, and, as for every key, a
key that is a product and also an alias (TK3).

**Converting.** `python tools/models.py convert PLAN` makes loose product files the models of one
product, from a plan of `key;product` rows. A model takes over the name, sources, versions,
identifiers, aliases and archive state of its file; its key becomes an alias. The conversion counts
what it would lose and stops before it writes anything when that is more than 0. A product that names a
loose file as its parent gets the key of the product that file goes to. A loose file that carries parts
or a parent of its own is refused: a model has neither. Without `--write` it only counts.

A loose file of another kind or another brand than the product is refused; the brand is `brand`, or the
publisher where there is no `brand`. A loose file with another publisher than the product is refused too,
unless the plan names the publisher of the model in an optional column `publisher`. A name that is the
publisher of the product or the brand itself gives no field; any other gives the model its `publisher`.

A plan with the columns `product_key` and `product_name` makes a product that has no file yet: it
takes the publisher, brand and kind of its models, as its sources the sources of its models (the
most used first), and the versions most of its models have. A code stands once in a product (TK4):
a code the product carries leaves its models, and a code at two or more models goes to the product,
once. The lint refuses a code that stands at the product and at a model, or at two models.

**Variants.** `python tools/models.py variant PLAN` makes a model a variant of another model, from a
plan of `key;product;basis` rows, where `basis` is the name of that other model, with an optional column
`into` for a basis in another product. The model leaves its product; its keys become aliases of the basis and of the product of the basis, and
its codes go to the basis unless that product already carries them. Its pages go to a free page
field of the basis. A page without a free field goes to the `alias_sources` of the basis, as a page of
the key in the plan, and is reported. Other versions and another archive state are reported, not kept. A product that would keep one model is refused,
and so is a variant with another publisher than its basis. Without `--write` it only reports.

`python tools/models.py fills` runs, on the whole dataset, the lookup of every fill tool for every
earlier key of a model and every key of a part, and lists per fill tool the keys a round would write again as a
product of its own. Every list must be empty. It runs locally, not in CI.

### Parts

A part is a piece of a product that gets no updates of its own: it is updated with the product, also
when it carries a name or a version number of its own. It is no product, no model and no alias. The
product lists its parts in `parts`, each with:

- `name`: the name as the source writes it;
- `source`: the page where the name can be read, and that it belongs to the product (TE1);
- optional `aliases`: the earlier keys of the part, from when it was a product or an alias. They stand
  at the part and not in the `aliases` of the product (TK3).

```yaml
key: sap/netweaver
parts:
- name: Message Server
  source: https://www.cve.org/CVERecord?id=CVE-2026-58240
  aliases: [sap/netweaver-message-server]
```

**Designating a part.** A part is designated by the key of its product and the key part of its name,
without the brand at its start (step 6 of the writing rule), joined by `#`: Message Server is
`sap/netweaver#message-server` and SAP Kernel is `sap/netweaver#kernel`. The product part stays: Apache
Camel AWS2 SNS of `apache/camel` is `apache/camel#camel-aws2-sns`.
`python tools/models.py resolve` gives the product and the part for that address, and for an earlier key of the part. The same part may stand at more
products, each with a source; a lookup then gives them all. A reader that looks up keys reads the
name of each part as a key (`brand/part`) and the `aliases` of the parts too, as every fill round does.

The lint refuses a part whose name as a key (`brand/part`), or an earlier key of which, is also a
product or an alias; two parts of one product whose names give the same key (`SAP Kernel` and `Kernel`
of `sap`); an earlier key that stands at two different parts, or is the name of another part as a key; and a name of which the key part is longer than 130 characters. The limit of 64 does not hold
for a part: its name can be that of a program library.

### Children

A product that runs only on another product and gets updates of its own, such as a plug-in that is
installed separately, is a product with a key of its own: a child. It may name the product it runs on in
`parent`: the key of that product (`parent.key`) and a page that shows the bond (`parent.source`, TE1).
A product has one parent at most, and none is required (TP8). The parent keeps no list of its children:
that list follows from the field.

The lint refuses a parent that is no product in TAXNMY (for an alias it names the key), and a
cycle: a product that comes back to itself through its parents. It checks this on every product,
also with `--changed`: a change that takes a parent out breaks files it does not touch.

### Identifiers

Existing codes are identifiers of a product, each with a source of its own (TK4): purl (without
version and qualifiers), winget package identifier, Homebrew token, CPE (vendor and product), GTIN,
the GUID a device reports itself to fwupd as LVFS names it (`lvfs`), and the name of the page of
endoflife.date that describes this one product (`endoflife`). A page of endoflife.date that lists
the models of a line of devices names no product, so its name is no identifier. The order number of the manufacturer (`ordernumber`) is the number under which the manufacturer sells a device, as it gives it itself in its CSAF advisory; a pattern such as `BMXP34*` names a range and is no order number. The vendor ID and product ID of a Matter device, as the Distributed Compliance Ledger of the CSA names it, in hexadecimal (`matter`, such as `117C:8E07`), name one model. The name of vendor and product as a CVE record writes it (`cve`) has that record as its source; a name that names several products, such as "iOS and iPadOS", stands as this identifier on each product it names. An identifier that is already on another product is a signal: the proposal goes to the
referee, which checks with TP3 whether it is a product of its own.

### Aliases

An alias is an earlier or other key of the same product or model. A proposal that matches a key or an alias
is a duplicate (TK3). A proposal that is a variant of an existing product or model becomes an alias of it
(TP3).

`alias_sources` holds pages per alias, such as the page of a variant: a list of `alias` and `source`.
An alias may stand there more than once, each time with another page. The field is optional and stands
where the alias stands: at the model for an alias of a model, else at the product. The lint refuses an
alias that is not in the `aliases` of the same product or model, an alias of a model at the product, and
the same alias twice with one page (TE1).

### Archived products

A product is archived when its publisher has ended it: it gets no more updates (TP10). Only a
change that proposes it sets `archived`, with a page of the publisher that shows the end; a change
that takes the product up again replaces it with `resumed` and a page that shows new updates.
Nothing in TAXNMY archives a product by itself, after a term or a count. An archived product keeps
its key and its aliases, and its file stays where it is.

### The referee

Every proposal arrives as a pull request and is judged against the rules of the referee (TR) and
the rules that protect against intent (TV). TE1, TK2 and TK3 are checked by code on every pull request
(the lint); TP1, TP3, TP5, TK2 and TE1 are judged by an AI with the source at hand, after code has settled what it can
(the gate). No rule is left untested because code decided another one (TR1). See
[referee/README.md](referee/README.md).

#### How code applies TV

How code applies TV1–TV6 (`tools/guard.py`, the lint, and `referee/prompt.md`):

| rule | what code does | outcome |
| --- | --- | --- |
| TV1 | Every text from a proposal or a source reaches the referee as data, and cannot write the markers of the message. The referee answers TV1; a *no* quotes the text that addresses it, and code finds that quote. | *reject* |
| TV2 | The message to the referee holds an `<identity>` block: whether the publisher and each domain is already in TAX, compared character by character. The referee is told not to judge that. | — |
| TV3 | The lint gives a signal for a publisher key, a product key within its brand, or a domain that is one or two characters from an existing one, or the same once characters that look alike are read as one (`0` and `o`, `rn` and `m`, …). A difference in digits only (another model number) does not count. | *parked*, with the existing item |
| TV4 | Nothing is required of a new publisher beyond its own site. A second source that a publisher file gives (`second_source`) must be a page that is not on the publisher's domain, that can be read, and that names the publisher's domain. The lint checks where it stands; the gate reads it. | *reject* when a given second source does not pass |
| TV5 | A change to an existing product is judged on what it changes. A change that replaces the brand is rejected; the product may be proposed again. A change that replaces the publisher stands on the evidence of the new publisher: a page of the new publisher, read now, names the brand. A source that moves to another domain passes only if the old source, read now, redirects there or names the new domain. A code that is changed or taken out, a new domain for machines, or another second source is held for a person. A change that only adds an alias, an identifier, a source for machines or a second source is judged on the addition; code accepts what it can show, and the rest gets the whole review. | *reject*, or *parked* for a code |
| TV6 | Every *yes* needs a quote that code finds in the source text. | *doubt*, so *parked* |

A proposal held for a person (TV3, or TV5 on a code) still goes to the referee, so that no rule is
left untested; a *reject* stays a *reject*, anything else is *parked* for a person.

## Scope

What TAXNMY records, and what not, is TP9. Services are covered by TP6, which is decided but not
yet in force. Names in other scripts than the Latin script are not accepted at this stage (TP5).
If technical specifications are added later, it will only be from a fixed vocabulary, with a unit
and a source for every value.

The schema accepts no fields other than the ones it defines, so a proposal with any other value is
rejected on TE1. A change of the scope goes through a pull request, like any other change (TG9).

## Repository layout

```
publishers/<publisher>.yaml          one file per publisher
products/<brand>/<product>.yaml      one file per product
schema/                              JSON schemas for both files
tools/                               the lint (writing rule, TE1, TK2 and TK3), the referee harness, the count of candidate sources (`census.py`), the filling from winget (`winget.py`), from Homebrew casks (`homebrew.py`) and from endoflife.date (`endoflife.py`), the references of LVFS and endoflife.date (`references.py`), the CPE and purl names that endoflife.date and the CPE dictionary of the NVD already know of a product in TAX, with the matches on the name alone that a reader judged with `prompts/cpe-name.md` (`knownrefs.py`), the order numbers from CSAF (`ordernumbers.py`) and of electric vehicles from Open EV Data, fueleconomy.gov and the RDW (`ev.py`), the finders of a source of the publisher itself, for a publisher (`ownsource.py`) and for a product (`ownversions.py`), and the models of a product: designating and converting them (`models.py`)
tests/                               tests for the lint and the harness
referee/                             prompt, test set and runs of the referee (TP1, TP3, TP5, TK2 and TE1)
```

How to propose a product: see [CONTRIBUTING.md](CONTRIBUTING.md).

## Stack

Stack: Python 3.12+ with two libraries, PyYAML and jsonschema; data in YAML, checked against JSON
Schema; GitHub Actions runs the lint on every pull request. The referee harness also uses the
Anthropic Python SDK (`requirements-referee.txt`); see [referee/README.md](referee/README.md).

## Licence

The data (`products/`, `publishers/`) is licensed under [CC BY 4.0](LICENSE). Data from
endoflife.date is used under its MIT licence, with attribution, and data from Open EV Data under
the CDLA-Permissive-2.0. The names of devices from the Matter ledger of the CSA, Zigbee2MQTT,
OpenWrt, LineageOS, the Connect IQ list of Garmin and the list of supported devices of Google Play
(read on 1 December 2026) are taken as facts, with the page of the source on every product; see [NOTICE](NOTICE) for each source and its terms.

The code (`schema/`, `tools/`, `tests/`) is licensed under the [MIT licence](LICENSE-CODE).
