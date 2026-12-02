# Sizing methodology

Start with an interval and label each workload number as an assumption, a
target, or a derived result. Convert daily counts to average requests per
second over 86,400 seconds. Use a separate peak factor or input for peak
provisioning. Request rate is arrivals per unit time. Concurrency also needs
an elapsed service or occupancy time. Tail latency needs a distribution and
cannot be inferred from the modeled average.

Byte units are decimal. One kB is 1,000 bytes, one MB is 1,000,000 bytes,
and one GB is 1,000,000,000 bytes. Rates in MB/s are throughput and daily GB
are volume. Logical retained bytes multiply the write volume by retention.
Replication, occupancy headroom, indexes and other overhead belong in
separate terms. Scenario files declare which terms are included.

The cases use hypothetical unit costs. Price per GB times GB gives a
currency amount. A retained-data estimate and a time window for billing are
separate assumptions. Explicitly track omitted compute, operations, network,
monitoring and staffing costs. Availability concerns access during a time
interval. Durability concerns preservation of committed data. RPO bounds
recoverable data loss and RTO describes a recovery-time objective.

## Fixture contract

Inputs declare a value, unit and meaning. Use JSON integers or exact numeric
strings such as `"0.25"` and `"1/3"`. Percentages use 0 through 100.
The calculator normalizes bytes, seconds and USD before arithmetic. Counts
and ratios are dimensionless. Names and meanings distinguish counts of
different entities for review.

Each calculation declares its ID, formula, unit and expected value in that
unit. Use previously defined names, integer constants, `+ - * /`,
`min`, `max` and dimensionless `ceil`. A literal zero can be compared
with or added to a dimensioned value. The calculator rejects mismatched
dimensions in additions and comparisons. Constraints use one comparison
and a plain-language reason. Verify output in declared units using exact
fractions. For proposals, copy a fixture, change the relevant assumptions
and approved expectations, then use `python -B -m studies calculate --file proposal.json`.

## Feed worked example

With 8,640,000 pages/day and 432,000 updates/day, the averages are 100
read/s and 5 publish/s. A fourfold peak assumption gives 400 and 20.
At 80% effective cache hits, 400 × (1 − 0.8) gives 80 candidate assemblies/s.
The 1.5 headroom factor brings planned demand to 120/s, the stated budget.
At a 70% degraded hit ratio, demand with headroom reaches 180/s.

Run `python -B -m studies calculate feed` and inspect the two cache outcomes.
The baseline constraint must fit `origin_budget`. Changing that input to
100/s in a local copy returns an error. The degraded calculation illustrates
a capacity shortfall, with a separate mitigation in the design. These values
describe modeled capacity and sensitivity. [Feed case](../case-studies/feed/README.md)
