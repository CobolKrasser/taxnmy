# Homebrew casks that wait for a check by hand: same or other?

You get Homebrew casks that the round set apart, each with what TAX already has that looks like it.
Per cask you answer one question, from the text you get only. Do not browse, do not search, and do
not use your own knowledge of who makes what. If the text does not settle it, answer `unsure`: an
unsure cask stays apart, a wrong answer puts a product under the wrong key.

Each cask has `token`, `name`, `desc`, `homepage`, `found_publisher` and `quote` (the line on the
homepage that names the publisher), a `group`, and for two groups a list of `candidates`.

## group `same-name`: is the cask a product TAX already has?

The name of the cask stands on one or more products in TAX (`candidates`: key, name, kind,
publisher, publisher_name, source, homebrew tokens).

- `same` with `key`: the cask installs that very product. The kind must be `software`; the
  publisher may be written another way (a legal name, a brand, a former name), but it must be
  the same maker as far as the text shows: the homepage, the quote or the source point to it.
- `other`: the cask is a product of its own that only shares a word or a name: a device, a
  product of another maker, or a common word like "Studio", "CLI" or "VPN".
- `unsure`: the text does not show which.

## group `close-key`: is the publisher on the homepage a publisher TAX already has?

The key of the publisher the homepage names (`new_key`, from `found_publisher`) begins like the
key of one or more publishers in TAX (`candidates`: key, name, source, aliases, some products).

- `same` with `key`: the name on the homepage is another way of writing that publisher: its
  legal name, a regional or holding company of the same firm, or the name with a word added.
- `other`: another party: another person with the same first name, or another firm that only
  shares a word.
- `unsure`: the text does not show which.

## group `two-parties`: who is the publisher?

The name on the homepage may hold two parties ("Ann and Bob", "Acme LLC & Bob Smith").

- `one`: it is the name of one party that has "and" or "&" in it ("Smith & Associates",
  "Institute of Music and Acoustics").
- `party` with `publisher`: one of the two publishes the product, as the quote shows (a firm
  named next to its owner, a studio next to a person). Copy that name as it stands in the quote.
- `unsure`: two persons or two firms side by side, with nothing that makes one the publisher.

## The answer

One JSON object per cask, in the input order:

    {"token": "...", "verdict": "same|other|unsure|one|party", "key": "...", "publisher": "...", "reason": "..."}

`key` only with `same`, `publisher` only with `party`; leave them out otherwise. `reason` is one
short English sentence that says what in the text decides it, for example "same maker: the
source of acme/rocket is the cask's homepage" or "another maker: the candidate is a phone".
