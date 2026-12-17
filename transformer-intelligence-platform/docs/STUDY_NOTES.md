# Study notes: the EEU transformer-load problem

Read these in order. About 45 minutes. Goal: you can explain the problem and
the solution to an EEU engineer without notes.

---

## 1. The problem in 60 seconds

A **distribution transformer** is the grey box on a pole (or on the ground)
that lowers the voltage so that nearby homes and shops can use the electricity.
Each transformer has a **rated capacity in kVA**, like a bus that has a maximum
number of seats.

If the customers connected to it use more than its rating for too long, it
overheats and can burn out. When it burns out, the whole neighbourhood loses
power.

EEU's problem (from the challenge brief, as pasted from the PDF; check it
against the PDF yourself):

| Fact | Number |
|---|---|
| Distribution transformers | 71,610 |
| Transformers with a load meter | about 1,000 (about 1.4 %) |
| Burnouts per year (Addis Ababa) | 227 |
| Share of burnouts with overload as the leading recorded cause | 34 % |
| Overloaded feeders found by EEU's master plan | 182 |

So EEU cannot see the load on about 98 % of its transformers, and it connects
new customers without knowing whether the transformer has room. The question
in the brief:

> How can we know the load on every transformer, and act before it burns out?

Two parts: **know** the load, and **act** early.

---

## 2. Key ideas, in plain words

**kW vs kVA.** kW is the useful power. kVA is the total power the transformer
must carry. They are linked by the **power factor (PF)**:
`kVA = kW / PF`. With PF 0.9, a 90 kW load needs 100 kVA. Transformers are
rated in kVA because the heating depends on the current, whatever the PF.

**Utilization.** How full the transformer is:
`utilization % = load kVA / rated kVA x 100`.
Example: 400 kVA on a 500 kVA transformer = 80 %.

**Peak vs average.** Households use little at night and much in the evening.
The transformer must survive the **peak**, not the average. In our prototype
"peak" means the 99th percentile of the hourly readings (it ignores one-off
spikes).

**Diversity (why 100 houses do not use 100 x their own peak).** Houses do not
all peak at the same minute. Example: 5 houses each peak at 5 kW (sum 25 kW),
but together they peak at only 20 kW.
* Diversity factor = 25 / 20 = 1.25 (sum of individual peaks / group peak)
* Coincidence factor = 20 / 25 = 0.8 (the same idea, upside down)

Sources use both names, so always check which one a document means. This is
why EEU cannot simply add up every customer's maximum load, and why our
estimator uses `1 + 1/sqrt(n)` as a first approximation (a placeholder, to be
calibrated).

**Three-phase transformers.** Most distribution transformers have three phases.
Load in kVA from a measurement:
`S (kVA) = sqrt(3) x V x I / 1000`
V = line voltage (volts), I = line current (amps).
Example: 400 V and 300 A gives 1.732 x 400 x 300 / 1000 = about 208 kVA.
In reverse, a 500 kVA transformer at 400 V can carry about
500000 / (1.732 x 400) = about 722 A.

**Phase imbalance.** If phase A carries 100 A, B 95 A and C 160 A, the total
looks fine but phase C is overloaded. Per-phase meters (EEU already has these
in Hawassa, according to the brief) can see this; a single total cannot.

**Overload is not instant death.** Oil-filled transformers can carry more than
their rating for a short time, but the larger the overload and the longer it
lasts, the more the insulation ages and the shorter the life. So 100 % is a
warning level, not a cliff, and the real limits need EEU engineers.

**Feeder vs transformer.** A feeder is the line that carries power from a
substation to many transformers. An overloaded feeder is not the same thing as
an overloaded transformer. Both matter; monitor them separately.

**Meters.** *AMI* = smart-meter system with two-way communication.
*AMR* = remote meter reading. A *transformer meter* measures the load of the
transformer itself. Customer meters measure each home. Our estimator uses
customer consumption to estimate what a transformer carries when it has no
meter of its own.

---

## 3. How our solution works

**Layer 1. Know.** Every transformer gets one source label:

| Label | Meaning | How shown |
|---|---|---|
| MEASURED | has a meter | a number |
| ESTIMATED | calculated from customers | a number **with a range** |
| UNKNOWN | not enough information | "unknown": we do not guess |

An estimate must never be shown as a measurement.

How the estimate is made (see `tip/estimation.py`):
1. Customer monthly kWh -> average kW (`kWh / 730`).
2. Busiest hour is higher than average (placeholder ratios: residential 2.0,
   commercial 1.6, workshop 1.8).
3. Adjust for diversity (`1 + 1/sqrt(n)`).
4. Divide by PF 0.9 -> kVA.
5. **Calibrate** against the metered transformers (median ratio of measured to
   estimated) and use the typical error as the range.

**Layer 2. Flag.** Rank transformers by loading. For estimates, flag the ones
whose *upper* end is at or above the limit as "verify first" (measure them).

**Layer 3. Act.** The connection checker asks: if we add these customers, how
loaded will the transformer be, and is there a better neighbour? It never
approves; it flags for an engineer.

Honest limits:
* Everything is simulated. The simulator shares some ideas with the estimator,
  so real accuracy will be worse. Real accuracy has to be measured on EEU's
  data.
* All thresholds (60/80/90/100 %, 80 % planning limit, PF, ratios) are
  placeholders. EEU engineers must set the real ones.
* We predict **load**, not every failure. Without temperature or oil data we
  cannot see the physical health of a transformer.

---

## 4. Questions to ask EEU (and your contacts)

1. How often are the ~1,000 metered transformers read (hourly? daily?), and
   per phase?
2. Do the customer-to-transformer records include monthly kWh?
3. Which customers have smart / prepaid meters, and can their data be
   aggregated per transformer?
4. How should load be established for unmetered transformers (estimation,
   field measurement, new meters)?
5. What loading limits does EEU use, and for how long may a transformer exceed
   its rating?
6. How does the Hawassa per-phase metering work, and what did it change?
7. What is the pilot district?
8. How are new connections approved today, and who decides?
9. How would an engineer want to receive an alert (screen, SMS, Telegram)?

Ask for **knowledge**, not confidential data. Real data comes through KAMA
after selection.

---

## 5. Reading and videos

I could not verify individual YouTube links from here, so I am not giving you
links I have not checked. Search YouTube for these exact phrases and pick a
short, recent video from a channel with clear diagrams:

* "distribution transformer explained kVA rating"
* "three phase power explained" or "three phase transformers explained"
  (the Engineering Mindset channel publishes tutorials of this kind)
* "diversity factor vs demand factor"
* "transformer overloading explained"

Pages I did find and that are worth reading:

* ABB, "How to Size a Transformer: kVA, Amps and Load Calculations Explained"
  (kVA and current formulas)
  https://new.abb.com/news/detail/138988/how-to-size-a-transformer
* Iowa State University, EE 455 notes, "Nature of Loads" (demand curves,
  diversified demand, diversity factor)
  https://wzy.ece.iastate.edu/Courses/EE455/02%20EE455%20Nature%20of%20Loads.pdf
* Iowa State University, EE 555, "Distribution System Transformers"
  (loading and overloading of distribution transformers)
  https://wzy.ece.iastate.edu/Courses/EE555/05%20Chapter%202%20Distribution%20System%20Transformers.pdf
* Electrical Engineering Portal, "Demand Factor, Diversity Factor, Utilization
  Factor and Load Factor"
  https://www.electrical-engineering-portal.com/demand-factor
* The Engineering Mindset, "Three Phase Transformers" (includes a YouTube
  tutorial at the bottom of the page)
  https://theengineeringmindset.com/?p=7430
* Optional data source for realistic household load shapes (licensed use):
  South Africa Domestic Electrical Load Metering, Hourly Data
  https://datafirst.uct.ac.za/dataportal/index.php/catalog/759

Suggested 3-day plan:
* Day 1: sections 1-2 of these notes, then the ABB article.
* Day 2: the Iowa State "Nature of Loads" notes (just the diversity part) and
  a video on three-phase power.
* Day 3: run the prototype, then explain every number on the dashboard out
  loud. Ask your contacts the questions in section 4.

---

## 6. Self-test (answers at the bottom)

1. What does EEU want to know, and by when? 
2. About how many of EEU's 71,610 transformers have a load meter?
3. A transformer is rated 500 kVA and carries 400 kVA. Utilization?
4. 400 V, 250 A, three-phase. How many kVA?
5. Five houses each peak at 4 kW, but together they peak at 15 kW. What are
   the diversity factor and the coincidence factor?
6. Why must a dashboard label a value "estimated"?
7. Does the brief promise that the pilot will reduce burnouts?

Answers:
1. The load on every transformer, early enough to act before it burns out.
2. About 1,000 (about 1.4 %).
3. 80 %.
4. 1.732 x 400 x 250 / 1000 = about 173 kVA.
5. Sum of peaks 20 kW. Diversity = 20 / 15 = 1.33. Coincidence = 15 / 20 = 0.75.
6. Because an engineer may act on it as if it were measured. An estimate has
   an error range and must be verified before important decisions.
7. No. Burnout reduction is tracked after the pilot, not promised.

---

## 7. Glossary

* **kVA**: apparent power, the unit of transformer rating.
* **kW**: real (useful) power.
* **Power factor**: kW / kVA.
* **Peak load**: the highest sustained load in a period.
* **Utilization**: load / rating.
* **Diversity factor**: sum of individual peaks / group peak (at least 1).
* **Coincidence factor**: group peak / sum of individual peaks (at most 1).
* **Feeder**: line from a substation to transformers.
* **Phase imbalance**: unequal load across the three phases.
* **Calibration**: adjusting an estimate so it matches meters that are known.
* **Pilot district**: the real area where the 12-week pilot happens.
