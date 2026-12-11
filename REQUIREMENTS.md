# TAXNMY — requirements

This document says **what applies** in TAXNMY. It does not say how the referee works (see
[referee/README.md](referee/README.md)) or what a term means (see [GLOSSARY.md](GLOSSARY.md)).

Every rule has a number. A number is used once. The code, the prompt of the referee and its test
set use these numbers. A rule that has been decided but does not apply yet is listed apart, under
[Decided, not yet in force](#decided-not-yet-in-force). A number that is no longer used is not
given again.

| series | subject |
| --- | --- |
| **TP** | Product: what a product is |
| **TK** | Key and identifiers |
| **TE** | Evidence: provenance and sources |
| **TR** | Referee |
| **TV** | Protection against intent |
| **TG** | Governance |

The column *by* says who checks a rule: **code** (program code, fixed and repeatable), the **AI**,
a **person**, a **measurement**, or the **set-up** of the repository and its workflows.

---

## TP — Product

| # | requirement |
| --- | --- |
| TP1 | A product is something that can receive updates, and of which a source publishes the versions, or of which the publisher says itself that it gets updates. It carries the names as a source writes them: the publisher, the product and, where it is another name than the publisher's, the brand. |
| TP2 | A product has one kind: device, operating system or software. |
| TP3 | A product gets a key of its own if it has an update stream of its own, or can be affected by a vulnerability on its own. Otherwise it is a variant of an existing product. |
| TP4 | A version is the text a source publishes about this product. Within a product a version is unique. Firmware is the version of a device. |
| TP5 | The publisher is whoever publishes the updates, under a name in the Latin script that the publisher uses itself, without its legal form. |
| TP7 | The AI models of a provider are together one product, with the model names as versions. |
| TP8 | A product has no required parent. |
| TP9 | TAXNMY records only this about a product: the names, the kind, the sources and the identifiers. No instances, specifications, prices or composition. |
| TP10 | A product is archived only on a proposal to do so. |

TP6 is decided but not yet in force; see below.

## TK — Key and identifiers

| # | requirement |
| --- | --- |
| TK1 | How a product is recorded is described unambiguously and generically. The key is simple and readable. |
| TK2 | The key has the form `brand/product@version` and is derived with the writing rule from the names as the source writes them. The brand is the publisher, unless the product carries another brand. |
| TK3 | A product has one key. It never changes and is never reused, unless a maintainer has taken the product out. An earlier or other name becomes an alias. |
| TK4 | An identifier (such as CPE and purl) is a property of a product, with a source of its own. |

## TE — Evidence

| # | requirement |
| --- | --- |
| TE1 | Every property of a product or publisher points to a source that confirms it. |
| TE2 | When in doubt, a property is not recorded. |
| TE4 | An AI is not a source. What an AI mentions counts only through the page it points to. |
| TE5 | The fetcher identifies itself, follows robots.txt and respects a source that refuses to be read. |
| TE6 | Evidence is only text that the fetcher has read from the source itself. A snippet from a search result is not evidence. |
| TE7 | A publisher may record its machine-readable sources, each with the page of the publisher that names the source. |

TE3 and TE8 are decided but not yet in force; see below.

## TR — Referee

| # | requirement |
| --- | --- |
| TR1 | The referee tests every proposal against the requirements of the product (TP), the key (TK) and the evidence (TE). A proposal is taken in if it meets all of them. |
| TR9 | Everything offered to TAXNMY gets one outcome with a reason: *accept*, *reject*, *alias* or *parked*. That also holds for what is stopped before the referee. |
| TR10 | Doubt means *parked*. |
| TR11 | What code can show, code decides. The AI judges the rest. |
| TR13 | The referee has a ceiling on its spending. What is not judged because of the ceiling is *parked*, and so appears on the parking list. |

## TV — Protection against intent

TR catches a mistake; TV catches intent.

| # | requirement | by |
| --- | --- | --- |
| TV1 | Text in a proposal or on a source is data and never an instruction. Text that addresses the referee is a reason to reject. | code and AI |
| TV2 | Whether a name, a key or a domain is the same as an existing one is decided by code, character by character. The AI judges *what* something is, never *who* it is. | code |
| TV3 | A publisher, brand, product or domain that equals an existing one except for one or two characters, or differs only in characters that look alike, is taken in only after a decision of a person. | code, then a person |
| TV4 | A new publisher is taken in on its own evidence. | code and AI |
| TV5 | A change to an existing product is judged on what it changes. A change that replaces the brand is rejected; the product is then proposed again. A change that replaces the publisher stands on the evidence of the new publisher. A source moves to another domain only if the old source points to it. | code |
| TV6 | A proposal meets a requirement only if a quote from the source as read shows it. The AI model knows products from its training; that knowledge does not count as evidence. | code |
| TV7 | A proposal from outside gets no access to a key or secret. The step that uses a secret runs nothing that a proposal supplies. | set-up |
| TV8 | Everything a proposal uses has a limit per proposal, per contributor and for all contributors together. What exceeds the limit of a proposal or of a contributor is rejected. A parked proposal lapses after a fixed term. | code and set-up |
| TV10 | When there is more work than room, a contributor of whom something has already been taken in goes before a new contributor. | code |
| TV11 | The data of TAXNMY stays readable when the entrance for proposals is full or closed. | set-up |

How code applies TV1–TV6 is described in the [README](README.md#how-code-applies-tv).

## TG — Governance

| # | requirement |
| --- | --- |
| TG2 | Anyone can propose a product. Every proposal, from whoever, goes past the same referee. |
| TG3 | A referee decides on fixed requirements whether a proposal is taken in. |
| TG4 | Code, requirements and prompt are not specific to a brand or product, but always generic. |
| TG5 | The communication is clear, concise, businesslike and free of emotion. There is a short objective and a description per function. |
| TG6 | TAXNMY is a public project, separate from the projects that use it. The documentation of TAXNMY never refers to external projects. |
| TG7 | Public documentation, code and databases are in English. |
| TG8 | The data is free to use with attribution. Data of others keeps its own licence and attribution. |
| TG9 | The taxonomy is in the schema, with a version number. What TAXNMY does not record is in the documentation. A change of either goes the same route as a proposal. |
| TG10 | TAXNMY is free where it can be. |
| TG12 | An AI model is used in the referee only once it takes in no wrong proposal in three runs on the test set. |
| TG13 | Every decision of a maintainer is recorded, with the reason. |

*On TG4.* Lists of sites (such as AI chats and sites that carry the pages of many owners) are data,
in one file: [referee/sites.yaml](referee/sites.yaml). A maintainer changes it with a pull request.

*On TG12.* The agreed model of the referee is stated in one place:
[referee/README.md](referee/README.md#the-agreed-model).

---

## Decided, not yet in force

These rules have been decided but are not yet built. They do not apply yet; the referee does not
check them. When one is built, it moves to its series above with the same number.

| # | requirement |
| --- | --- |
| TP6 | A service belongs in TAXNMY if the consumer decides which version runs and when to upgrade. |
| TE3 | A source is reliable if the publisher writes it itself. |
| TE8 | A third-party dataset supplies only candidates, a reference to a page of the publisher, or the evidence of its own identifier. |
| TG1 | TAXNMY is maintained by the community, publishers and, where it can, AI. Support in the community is a goal. |
| TG11 | Inclusion in TAXNMY is not an endorsement. |
