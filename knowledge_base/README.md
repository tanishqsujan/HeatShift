# Knowledge base

One short file per source, named `NN_name.md`. Only files whose names start with two digits are indexed.
`SOURCES.md` lists every source and the known gaps.

## File format

Each file starts with a header, then sections:

    source: <title of the document>
    publisher: <who published it>
    url: <link>
    date: <date published or checked>
    authority: <official / news / secondary / guidance, and any warning>
    country: <UAE / GCC / international guidance>

    ## [ID] Section title
    A short, self-contained paragraph (one rule or topic).

## Chunking rule

The index builder will split each file at `## ` headings. One section is one chunk. The `[ID]` in the heading is the citation shown to the user, for example `[MOHRE-3]`. Each chunk keeps the file's source, url and date as metadata.
