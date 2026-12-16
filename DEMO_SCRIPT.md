# Demo script (about 2 minutes)

Live URL: https://kazma10--ppa-matchmaker-web.us-east.modal.run

Two ways to run it. Either way, open the landing page a minute early so the Modal workers are warm.

- **Hands-free:** on the landing page click **Watch the guided demo**. The app plays every step with captions, a spotlight and zoom on each step, and a pointer that clicks the buttons (about 110 seconds). It replays a recorded run, so it makes no AI calls.
- **Manual:** follow the "Do" column.

| Time | Do | Say |
|---|---|---|
| 0:00 | Landing page, let the match map play once. | "Companies want to buy renewable power directly from wind and solar farms. Finding the right project and agreeing a price takes brokers weeks. Greenlight does it with AI agents in seconds." |
| 0:15 | Click **Try it yourself**. Click the **Northwark Data Centres** demo buyer. | "A buyer describes what they need in plain English: a London data centre, 5 GWh a year, wind or solar, at most £80 per megawatt hour. Claude turns that sentence into a structured brief." |
| 0:30 | Click **Screen offers**. Point at the 16 tiles, then the Modal chip and the parallel stat. | "Every project is screened at the same time: 16 independent jobs on Modal, one per project. Fourteen are rejected with a reason. Two fit." |
| 0:45 | Point at a **Why you should meet** box and the score bars. | "For each match, a Claude matchmaker agent explains why these two should meet, and the score is broken down so nothing is a black box." |
| 1:00 | Click **Strategy tournament**. Point at the grid, the Winner cell and the Judge box. | "Now the buyer's agent plays three strategies, aggressive, balanced and cooperative, against every provider at once: six Claude-versus-Claude negotiations, each on its own Modal container. Aggressive wins Fenland at £74 but loses Moray entirely. The winner is picked by code, cheapest valid deal; a Claude judge explains the trade-off. A rules validator checks every price, and the provider's confidential floor never reaches the browser." |
| 1:25 | Click **Approve as buyer**, then **Approve as provider**. | "Agents propose, humans decide. Nothing unlocks until both sides approve identical terms." |
| 1:40 | Click **Book intro call**. Point at the booking card, then the 1soul events card. | "Once both approve, a booking agent takes over: it picks the slot, writes an agenda for this deal into the calendar invite, and picks an upcoming 1soul event to meet at when one is listed." |
| 1:50 | Scroll to the banner or footer. | "The projects are synthetic and the term sheet is a simulation. The agents, the Modal parallelism and the 1soul events are real." |

## Tracks to mention

- **01 Best agent on Modal:** one Modal job per offer for screening, and one per (offer, strategy) in the tournament.
- **02 1soul integration:** match → approved terms → booking agent → calendar invite and live 1soul events.
- **03 Matchmaker:** the Claude "Why you should meet" reason on every match.

## If something goes wrong

- **"Rate limit" message:** each visitor gets 30 AI runs an hour. Use another network or wait.
- **Agents show "Fallback rules":** Claude was unreachable; run it again.
- **First click feels slow:** the workers were cold; reload the page and wait 15 seconds.
