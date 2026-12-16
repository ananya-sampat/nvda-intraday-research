# Publication and data provenance

## Source and attribution

Historical market data were provided by Databento; the underlying source was **Nasdaq TotalView-ITCH** (`XNAS.ITCH`, MBP-1). MBP-1 is a Nasdaq venue feed, not consolidated US market data. This attribution does not grant redistribution rights.

The repository excludes raw feeds, processed market-event files, reconstructable price or volume series, event-level records, individual trade and child-order ledgers, dated forecasts, fitted private model artifacts, credentials, and private enrollment records. The four included figures and the CSV files in `results/evidence/` contain grouped aggregate research summaries only. They do not contain timestamped observations or row-level fills. The paper and notebooks use these same aggregates.

The [publication manifest](../results/evidence/publication_manifest.json) hashes this sanitized public copy. It is separate from the private archival manifests and does not attest to data-provider permission or reproduce the source-data hashes.

## Rights limitation

The public terms are not enough to verify the purchaser-specific redistribution rights for this project. Databento's [User Agreement, §§1.5–1.6](https://databento.com/legal/user-agreement) makes redistribution subject to the applicable data-provider terms and requires source attribution. Nasdaq's [U.S. Equities and Options Data Policies, §3](https://www.nasdaqtrader.com/content/AdministrationSupport/Policy/USEquitiesandOptionsDataPolicies.pdf) defines Derived Data in terms of whether exchange information can be reconstructed and notes that some price-derived outputs are fee-liable. The account-specific Databento and Nasdaq agreement, and written permission or fee status for public redistribution of these aggregate NVDA findings, were not available for this review.

Accordingly, this release withholds all raw, reconstructable, event-level and individual outputs. The remaining aggregates are coarse summaries and are included with this limitation disclosed; this document is not a legal determination that their redistribution is permitted under every purchaser or exchange agreement. If the applicable account terms do not authorize these summaries, the affected CSVs, figures, notebooks and result-bearing passages must be removed or replaced before further distribution. Confirm the account-specific terms with Databento/Nasdaq before relying on the public copies.

## Reproduction boundary

Code, tests, configurations and synthetic shadow-demo inputs are provided for inspection. Exact historical replay requires separately obtained, properly licensed inputs and private research records that are not in this repository. A reader cannot recover the market tape or individual historical orders from the published aggregates. See the [data requirements](../data/README.md) and [reproduction guide](../REPRODUCIBILITY.md).
