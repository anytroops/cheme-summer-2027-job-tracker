# Methodology

## Goal

This repository tracks U.S. Summer 2027 internships for a chemical engineering student who:

- graduates in 2028
- is a U.S. citizen, so roles that require U.S. persons or no sponsorship are kept
- prefers the **NYC / NJ metro** and the **Chicago metro**, but wants to see good roles anywhere in the U.S.

The tracker is selective. It is not a complete list of every internship.

## Company tiers

There is no baseline offer to compare against. Instead, each employer gets a standard, company-level tier:

| Tier | Meaning | Examples |
|---|---|---|
| **Tier 1 · Top** | The most selective flagship ChemE programs: highest pay, strongest resume signal | P&G, Dow, Chevron, J&J, Merck, Pfizer, Regeneron, 3M, Air Products |
| **Tier 2 · Strong** | Large, well-known employers with established intern programs | Kraft Heinz, Mondelez, General Mills, IFF, Baxter, BD, Ingredion |
| **Tier 3 · Accessible** | Established mid-size employers with formal programs where offers are usually easier to get | Momentive, Insmed, Stepan, Givaudan, AAK, Ferrara |

Tiers describe the company and its program, not any specific team. They live in [`config/companies.json`](config/companies.json) with a one-line reason each, so they are easy to audit and change.

Companies marked `"manual": true` are good fits whose career sites have no feed the tracker can read automatically (or one that hasn't been verified yet). They are listed in the README under **Check these manually** with a careers search link, and their roles still appear if they show up in another source.

## Role types

A posting qualifies when its title is an internship or co-op and matches one of these functions:

| Type | Typical titles |
|---|---|
| Process / Chemical Engineering | chemical engineering intern, process engineer, MS&T, scale-up, tech transfer, upstream/downstream, refining |
| R&D / Product Development | R&D, research, formulation, product development, materials, polymers, metallurgy, packaging |
| Manufacturing / Operations | manufacturing, production, operations, plant, reliability, equipment |
| Quality / Regulatory | quality, QA/QC, food safety, validation, regulatory/CMC |
| Supply Chain / Procurement | supply chain, procurement, sourcing, logistics, demand/supply planning |
| EHS / Sustainability | environmental, health and safety, sustainability |
| General Engineering | a generic "Engineering Intern" title, kept only when the posting text mentions chemical engineering |

Titles in clearly unrelated functions are dropped: software/IT/data, finance/accounting, marketing/sales, HR, legal, communications, MBA roles, and engineering roles for another discipline (mechanical, electrical, civil and so on) unless the title also says chemical, process, materials or polymer.

## Eligibility filters

A posting must also:

- be a Summer 2027 internship or co-op (titles naming another season or year are dropped)
- be located in the United States
- not be limited to graduate (master's or PhD) students
- belong to a company in `config/companies.json`

## Preferred areas

- **🗽 NYC / NJ metro**: NYC, Long Island, Westchester (Tarrytown, Purchase, Valhalla and more), Fairfield County CT, and all of New Jersey (the pharma and chemicals corridor).
- **🌆 Chicago metro**: Chicago and suburbs such as Deerfield, Abbott Park, Naperville, Bedford Park, Westchester IL, Lake Zurich, Des Plaines and Aurora.

These roles get their own README sections, sorted by tier then newest, and a separate GitHub issue when new.

## Sources and reliability

- Employer Workday career sites (most large chemical, pharma and food companies use Workday)
- The public Simplify Summer 2027 internship list
- Greenhouse, Lever, Ashby and Oracle adapters are available for employers that use them

Employer links win when the same job appears in more than one source. A posting is archived only after it is missing from three successful checks of its source in a row; a source that fails never closes its jobs. Source failures are recorded in `data/metadata.json`.

Run the manual **Check job sources** workflow (or `python -m tracker.cli check-sources`) to see per-source counts without changing data. A source that keeps failing usually means the company changed its Workday site name; fix it in `config/sources.json`.

## What the tracker cannot know

- Team quality, manager, or exact projects
- Final pay, housing, or return-offer odds
- Whether an application window has quietly closed before the posting comes down

Use it to decide where to apply, and read each posting before applying.
