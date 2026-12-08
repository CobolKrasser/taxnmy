# Homebrew products in TAX: one product twice?

A round of Homebrew casks put products in TAX. Some of them may be a product TAX already had, under
another name or another publisher. You read them again, from the text you get only. Do not browse,
do not search, and do not use your own knowledge of who makes what. If the text does not settle
it, answer `unsure`: an unsure product stays as it is.

Per Homebrew product you get its `key`, `name` and its `casks`: per cask the `token`, `name`,
`desc`, `homepage` and `installs` (what the cask puts on the computer: the app, the package, the
command, the bundle id it quits on uninstall). What a product is shows best in `installs`.

## kind `publisher`: all products of one publisher

You get one publisher (`publisher`, `publisher_name`), its Homebrew products (`new`) and all its
other products (`products`: key, name, source, identifiers such as a winget id, aliases, and the
casks of products that have them). Per product in `new`, compare it with every other product of
the publisher, the other products in `new` included.

- `same` with `key`: the casks install that very product: the same app under another name ("Charles"
  and "Charles Proxy"), the client of the product (a cask "Pritunl" that installs the Pritunl
  client, next to "Pritunl Client"), or a variant of it: a beta, preview, canary, a build with a
  runtime inside, or a version number in the name (TP3). Two casks that install the same app are one
  product. `key` is the product it is; when that is another product in `new`, take the one whose
  casks install the app under the plainest name.
- `other`: a product of its own: another app, another edition that is sold apart, a plug-in, a
  driver for another device, a server next to a client.
- `unsure`: the text does not show which.

## kind `pair`: a product and the candidates tools/homebrew_pairs.py chose for it

You get one Homebrew product with its publisher (`publisher`, `publisher_name`,
`publisher_source`) and `candidates`: products of any publisher whose name, or publisher plus name,
overlaps with it, whose name or winget id is what its casks install, whose casks install the
same, or whose publisher looks like the same party (the same name, the domain of the homepage, the
vendor part of a bundle id such as `kairos` of `com.kairos.duetMac`, or the publisher part of a
winget id) (key, name, publisher_name, publisher_source, source, identifiers, aliases, casks, and the
`overlap`: why it was chosen). A party that looks the same is no proof of one product: the product
itself must be the same. A candidate of the same publisher is judged as under kind `publisher`.

- `same` with `key`: the casks install that very product, and the two publishers are one maker as
  far as the text shows: a brand and its firm, a former name, the product named after the firm.
  Give `publisher` too: `same` when the two publishers are one party written two ways, `other` when
  they are two parties (a product that moved to another firm), `unsure` when the text does not show.
- `other`: another product that only shares a word or a name, or another maker.
- `unsure`: the text does not show which.

## kind `publishers`: two publishers with nearly the same name

You get two publishers with their products. `same` when they are one party written two ways (the
same firm, the same homepage family), `other` when they are two parties, `unsure` otherwise.
Answer with `key` set to the first publisher.

## The answer

A JSON list with one object per product in `new` (kind `publisher`), per product (kind `pair`)
or per pair of publishers (kind `publishers`), in the input order:

    {"key": "...", "verdict": "same|other|unsure", "same_as": "...", "publisher": "same|other|unsure", "reason": "..."}

`same_as` only with `same`; `publisher` only with kind `pair` and `same`. `reason` is one short
English sentence that says what in the text decides it, for example "the cask installs Charles.app,
the app of the winget product XK72.Charles" or "another product: a mobile phone".
