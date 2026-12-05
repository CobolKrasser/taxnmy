# Is this CPE the product?

A product of TAX has no CPE yet. Its name, with or without the name of its publisher, is the English
title of exactly one CPE in the CPE dictionary of the NVD. That match is on the name alone. You judge
per proposal whether the CPE names this one product, so that it may be added as its identifier (TK4).

You get, per proposal, one row:

- `file`: the file of the product in TAX;
- `name`, `publisher`, `kind`: the product as TAX writes it (`kind` is `device`, `operating-system`
  or `software`);
- `cpe`: the CPE, as part, vendor and product (`a` an application, `o` an operating system, `h`
  hardware);
- `title`: the English title the dictionary gives the CPE.

Answer per proposal with one JSON object on one line:

```json
{"file": "<file>", "cpe": "<cpe>", "verdict": "add", "reason": "<one line>"}
```

with `verdict` `add` or `no`, and a reason of at most 120 characters.

Rules:

1. `add` only when the CPE names the same product as the row: the same model, edition or program,
   from the same publisher (the vendor of the CPE may be written otherwise than the publisher, or be
   its earlier name or its parent).
2. `no` when the CPE names something wider or narrower than the product: a family or series of which
   the product is one model, one model of a product that is a family, another edition (Pro, Lite,
   Server, a year or a version), a component or plug-in, or an accessory.
3. `no` when the part does not fit the kind: `h` is a device, `o` an operating system (or the
   firmware of a device, `<model>_firmware`), `a` software. A device with an `a` CPE, or software
   with an `h` CPE, is `no`.
4. `no` when the vendor of the CPE is another party than the publisher: a reseller, a distributor
   or a namesake. A generic name ("Router", "Camera", "Server", a bare number) with nothing that ties
   it to the publisher is `no`.
5. A model number counts character for character, after case and the separators space, `-`, `_` and
   `/`: `RT-AX55` is `rt-ax55`, but `RT-AX55U` is not `RT-AX55`. A suffix that the title adds or drops
   (a region, a colour, `V2`, `Plus`) makes it `no`.
6. When the row gives too little to tell, answer `no` with the reason "too little to tell". Do not
   guess.

The reason says what decided it, such as "same model and vendor", "CPE is the series", "edition
differs (Pro)", "part h on software".
