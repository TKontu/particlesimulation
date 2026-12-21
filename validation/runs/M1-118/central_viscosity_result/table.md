# The central viscosity form with the exact wall map

LLM-built, not expert-reviewed. Program `2ca19a5dcc728768ce3f832c75f10c928419ae7c`.

**Word by RULES.md: kept**

| run | status | torque inner [%] | outer [%] | largest profile error [%] | at [mm] |
| --- | ---: | ---: | ---: | ---: | ---: |
| `couette_050` | done | -0.91 | -0.89 | +1.97 | 12 |
| `couette_100` | done | +2.13 | +2.15 | +2.54 | 13 |

| run | prediction | met |
| --- | ---: | ---: |
| `couette_050` | torque -0.8 %, margin 1.0 | yes |
| `couette_050` | inner and outer torque equal within 0.1 % | yes |
| `couette_050` | largest profile error +2.0 % at 12 mm, margin 0.5 | yes |
| `couette_100` | torque +2.3 %, margin 1.0 | yes |

| splash | without the form | with it |
| --- | ---: | ---: |
| sump_scatter_pa | 93.19 (passes) | 92.96 (passes) |
| runaways | 0 (passes) | 0 (passes) |
| torque_nm | 0.1447 (passes) | 0.1618 (passes) |
| late_bath_spread_pct | 0.005 (passes) | 0.0052 (passes) |
| put_back_pct | 0.0843 (passes) | 0.0771 (passes) |
| ledger_closes | True (passes) | True (passes) |
| program_checks | True (passes) | True (passes) |

Splash torque with the form: +11.8 %. Expected 0 to +7.6 %, with 5 points of drift each way: inside. Reported, decides nothing.

GPU tests: 322 passed, 0 failed, 2 ignored. Alone on the card: yes.
