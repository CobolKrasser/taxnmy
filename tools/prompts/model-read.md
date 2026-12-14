# Is this one product with one model?

You get a list of products from a catalogue of products that get updates (devices, operating systems,
software). The list is sorted by publisher; the part of the key before the slash is the publisher. Read
each product next to the other products of the same publisher in the list.

Terms:
- The **publisher** is the brand: Apple, Mozilla, Couchbase. The publisher belongs to the name. When the
  name holds only a general word, read it with the publisher in front: "Server" of Couchbase is Couchbase
  Server.
- A **product** is what the user names: Firefox, iPad, iPhone, Surface Laptop.
- A **model** is an edition of a product with a series of updates of its own: a generation, a numbered
  successor, a year, a hardware version, a range of serial numbers, a build for one operating system, a
  release line. Example: Apple is the publisher, iPhone is the product, and iPhone 16, iPhone 16 Pro and
  iPhone 16 Pro Max are models. Every type of a device is a model of its own, even when the name does not
  say how it differs. Colour, memory and storage do not make a model: that is group 3.

Give each product exactly one group:

1. **One product, one model.** The name is the product itself; the name holds no mark of an edition. Also:
   a model code that is the product itself (RT-AX58U, FX5U-32MT), and a general word that with the
   publisher in front is a product (Server of Couchbase).
2. **Hardware line.** The name is a product name followed by a generation, sequence number, year, hardware
   version or range of serial numbers, with or without an addition such as Pro, Max, Plus, Mini or Lite
   (iPhone 16 Pro, Watch Series 10, Surface Laptop 5, ThinkPad P16v Gen 3, Moto G Power 2026, OC200 v3).
3. **Variant.** The name carries a region, connection (wifi, LTE, 5G), storage size, colour or bundle of a
   product.
4. **Build per operating system.** The name carries the platform the program is built for (Firefox for
   Android).
5. **Edition or channel.** Software only. The name carries an edition (Free, Pro, Enterprise) or a channel
   (ESR, LTS, Beta, Preview, Nightly).
6. **Version in the name.** The name carries a version or release of a product (Windows Server 2022, Linux
   Enterprise 15 SP6).
7. **Family or series.** The name is a family, series or line above products (SIMOTION, 7 Series, Gemini
   PET/CT family).
8. **Part of another product.** A module, plug-in, extension, library for, or firmware of another product.
9. **List.** The name names two or more products together (Latitude 3480/3580).
10. **No product, or the name does not say.** Even with the publisher in front the name shows no product: a
    kind of product of a maker with many products (Router of TP-Link, Smart TV 4K), a company, or
    unreadable.

Rules:
- Choose the group from the name, the key and the neighbours in the list. Do not look anything up; use
  only the list you get.
- A model code without a product name in front is group 1, even when many neighbours have other model
  codes.
- A product name followed by a sequence number is group 2, even when the product without the number is
  not in the list. `product` is then the name without the number and the addition (iPhone), `mark` the
  rest (16 Pro).
- When in doubt between group 1 and another group: choose the other group and put "doubt" in `note`.
- For groups 2 to 6: fill `product` with the name of the product this is an edition of (without the mark),
  and `mark` with the mark as it stands in the name. When that product itself is in the list, put its key
  in `product`.
- For groups 7 to 10: `product` and `mark` empty, except for group 8: there `product` is the product this
  is a part of, when the name says so.
- For group 1: `product` and `mark` empty.

Answer: one JSON object with `rows`, exactly one row per product of the list, in the same order, with the
key copied character for character. Each row has `key`, `group` (the number 1 to 10), `product`, `mark`
and `note`. `note` is empty or at most five words. An empty field is the empty string.

Before you answer, check that the number of rows equals the number of products in the list.
