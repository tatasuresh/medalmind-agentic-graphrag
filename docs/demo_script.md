# MedalMindAgent: demo video script (about 4 minutes)

Open the live app, switch on Presenter mode (P) for recording, and use Space to run each question and the arrow keys to move on.
Order matters: it walks from "simple" to "complex", and each step shows which kind of RAG is enough.

**0:00 Hook (20 s).** "Some questions need one lookup. Some need an investigation. We built RAG, GraphRAG and an agent on TigerGraph and ran the same questions through all three to find out which is which." Show the three columns.

| # | Question (sample list) | Say | What the screen proves |
|---|---|---|---|
| 1 | **Look-up** (eval-015, nations in Athletics 2016 Men's 400 m) | "One named event. All three get it right. RAG is the cheapest, so the agent is overkill." | Same answer in all columns; the agent used more steps and tokens |
| 2 | **Ranking** (eval-027, cycling 2012, most competitors) | "Comparing a whole sport. RAG says 'missing evidence'. GraphRAG's event table answers it. You don't need an agent here either." | GraphRAG and the agent right, RAG wrong; GraphRAG a bit cheaper |
| 3 | **Counting** (eval-038, athletics 2008, more than 40 competitors) | "Counting needs every matching event. RAG and GraphRAG estimate. The agent asks TigerGraph for an exact count, in two steps." | RAG and GraphRAG wrong, agent exact (21) at about RAG's cost |
| 4 | **Time hop** (eval-031, men's 62 kg weightlifting before 2016) | "Three systems, three answers. Only the agent hops to the previous Games." | `previous_games` then `find_events` in the agent column |
| 5 | **Venue + date** (eval-050, Olympic Stadium, 6-9 Aug 2012) | "The event is never named. The agent filters the graph on venue and date." | Agent right; the others name famous athletes |
| 6 | **Agent overspends** (eval-001, replayed) | "The answer is in the text. Watch the agent: 10 steps, the duplicate-call guard, and a step budget it still runs out of. Use the cheapest sufficient tool." | Agent cost many times the others, and fails here |

**3:00 Type your own (30 s).** Click one of the "Try" chips or type a question. Point out that there is no reference answer, so the app says whether the three agree and which was cheapest.

**3:35 Close (25 s).** Show the "When to use what" guide, now filled in: look-ups need RAG, ranking needs GraphRAG, counting, time hops and venue-and-date need the agent. "97% for the agent against 53% for RAG on the public set. And we show you where it isn't worth it."

Notes for the take: start TigerGraph first (the chip must say "TigerGraph ready"), and use Live mode for samples 1 to 5. Question 6 always replays because it can take over a minute live. If a live run is slow, switch to Replay; the recordings are real runs.
