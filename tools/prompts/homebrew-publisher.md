# Who publishes this cask?

You read the homepage of one Homebrew cask and name the publisher: the company, organisation or
person that makes and distributes the software. You read it off the page; you do not use your own
knowledge of the product.

You get, per cask:

- `token`, `name`, `desc`, `homepage` as the cask gives them;
- `text`: the text of the homepage (and its footer), as a reader without a browser fetched it.

Answer per cask with one JSON object:

```json
{"token": "<token>", "publisher": "<name as the page writes it>", "quote": "<verbatim text from `text`>"}
```

or, when the page does not show it:

```json
{"token": "<token>", "publisher": null, "quote": null, "reason": "<why not>"}
```

Rules:

1. `quote` is a piece of `text`, copied character for character (at most 200 characters), that
   shows who the publisher is: a copyright line ("© 2025 Example Ltd."), "made by …", "developed
   by …", "a product of …", an imprint or "about us" line. Code checks that the quote stands in the
   text; an answer whose quote is not found counts as "not found".
2. `publisher` is a name that stands in `quote`, as the page writes it, without "©", the year or
   "All rights reserved". Keep a legal form (Inc., GmbH, Ltd.) as written.
3. The product name alone is no publisher, unless the page says that it is also the name of the
   maker ("© 2025 Example" on the page of Example).
4. A hosting service, an app store, a theme, a font or a site builder in the footer ("Powered by
   …", "Built with …", "Hosted on …") is not the publisher.
5. Without such a line, answer "not found". Do not guess from the domain, the name or what you know.
