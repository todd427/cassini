Yes. And potentially with **considerably less development effort than Réidh**, because CriticalLink already has much of the geographical and data acquisition infrastructure.

The fundamental game mechanic would be getting people and essential supplies safely from A to B in a changing emergency environment.

**CriticalLink: Find a way. Save the day.**

## **1. Five possible game modes**

[Rescue Team 4](https://images.openai.com/static-rsc-4/Cmp3D8O2VMZFN7UdiUMVmEL4PYngKlIuGscXvRakZpCOBBotSoxzihoOpfegrAEycqbSFVZMSa-Wtl4paoXtL8zPkYAWrSkOofJWu9Pt6BzpkttvuVF2ekwaEhVXdNRS9IY73vZh-fYXn5okZJYIvKc7YwjZo3265RuUs4AnvvA?purpose=inline)

**Escape**

You are a civilian trying to reach safety during an unfolding emergency. Roads become unavailable, information is incomplete and circumstances change.

Can you get home safely?

[Mosambik: Hunderttausende von Hochwasser betroffen | WEB.DE](https://images.openai.com/static-rsc-4/iNBfVHWXsVv4v6ZaaSVEdE11zanny3V00Sfs-UhueK_2Gl7VpQkQwJ_qR-tn4S8IDpbGjswo8Hn76tNbxtCU1Ji5URgrRVZ89Hxh9wi95XyYdxTnFVlt7-RVlPUlWX8NERl04lG-qImHMV4fayO9rPjSEGNsNRobEC_7PZwshp8?purpose=inline)

**Lifeline**

Deliver food, water and medical supplies to isolated communities while managing limited resources and changing road conditions.

[徒歩及び車による時系列水害避難行動シミュレーション | Use Case | PLATEAU \[プラトー\]](https://images.openai.com/static-rsc-4/OpQErqihrosSVu7nYzP_grum_l-bnURW_P3q3PyW9gMGaPw7_Q0mD0T9SvugHKbH8XBwmPBHwZx2-KC3jKEFo3nmlZ2bVupVIPAEOEtImkS975e-pFqqFMVWz4fB5FANDUDU0E1jhDfiueKY635XNHWpfbYXYvw8DmFXWwbrnnA?purpose=inline)

**Evacuation**

Coordinate the safe movement of a simulated population away from an affected area. Consider transport availability, accessibility and shelter capacity.

[Flooding in South Africa - Activaciones de carta | Carta Internacional Espacio y Grandes Desastres](https://images.openai.com/static-rsc-4/70b8-t5bpcVkhGMUU9c2ft5jzGC0dGay7EKfmXYN6XuTPcNt7z_fTOBC-3MFrryHAclIP_O6cp9wSRyjoFOf_3ggFV8BaGEvlmYlYdJBGmuqA1EgmWKt-UjnVGlFqVXOD2fqyzMl-TToilL4njqx-UxJXm_KNLl02c3C-oDVsig?purpose=inline)

**Investigator**

Examine satellite imagery, incoming reports and conflicting information. Establish which routes are genuinely usable and which reports require verification.

This would make EIP part of the gameplay.

[Emergency Command Center (ECC) | Devpost](https://images.openai.com/static-rsc-4/f78xwq8WByWdVq3YfDx7DP4W64Vegpw29Gm6GJCOdHCw38vqBIKIxoPX6eBjay82wEbIhJJ-Kc9AwMeUGDowj_gSrsJhBunKE3_kG2cui6p4tpYCf8WmmXvEm_llbOObaGfXfUfqNU-7DhOnh73kByAcF0nRSzUd4SEaQp99750?purpose=inline)

**Coordinator**

Manage multiple civilian assistance missions simultaneously. Allocate resources, coordinate teams and respond to changing conditions.

Potentially cooperative multiplayer.

## **2. A playable example**

Imagine a fictional town experiencing severe flooding. You need to deliver essential medical supplies to a relief centre.

CRITICALLINK · MISSION 001

# **The Last Delivery**

Essential medical supplies

Fictional exercise

Inspect available evidence

**Route A**

8 km · 12 min

Select Route A

**Route B**

12 km · 19 min

Select Route B

**Route C**

10 km · 16 min

Select Route C

Synthetic geography, travel times, outcomes and scoring for demonstration purposes.

The important lesson: **the shortest route is not necessarily the safest route.**

## **3. EIP becomes a game mechanic**

This is where CriticalLink could differentiate itself from conventional routing and emergency management games.

| Information source             | Gameplay implication                                |
| ------------------------------ | --------------------------------------------------- |
| Recent satellite observation   | Strong environmental evidence                       |
| Historical satellite imagery   | Useful baseline, potentially outdated               |
| Official road closure          | Authoritative restriction                           |
| Social media report            | Requires verification                               |
| Conflicting eyewitness reports | Uncertainty requiring investigation                 |
| Missing information            | Unknown conditions, not necessarily safe conditions |

Players earn points for establishing reliable information, not merely for arriving quickly.

They could spend simulated time investigating evidence before committing to a route.

That introduces a genuinely interesting tension between urgency and certainty.

## **4. The difference between CriticalLink and Réidh**

|                                | CriticalLink                         | Réidh                                 |
| ------------------------------ | ------------------------------------ | ------------------------------------- |
| Fundamental question           | How do we get there safely?          | How do we prepare for the unexpected? |
| Gameplay                       | Navigation, logistics, investigation | Strategy, decisions, preparedness     |
| Player role                    | Navigator or logistics coordinator   | Crisis manager                        |
| Core technology                | Geospatial routing and evidence      | Scenario generation and execution     |
| Primary satellite contribution | Environmental observations           | Geographical and situational context  |
| Typical session                | 3–15 minutes                         | 15–60 minutes                         |
| Consumer accessibility         | Very high                            | High                                  |
| Existing implementation        | Partially developed                  | Proposed                              |

They could eventually share a scenario engine.

## **5. Daily challenge**

This might be the simplest and most commercially interesting addition.

Every day, CriticalLink generates a new routing puzzle based on a real geographical location and a simulated emergency.

Players receive identical starting conditions and compete on:

Safety

**40%**

Evidence verification

**25%**

Mission completion

**20%**

Resource efficiency

**10%**

Travel time

**5%**

Proposed game scoring weights.

Safety dominates the scoring. Recklessness is not rewarded.

Players can share their results without revealing the solution, much as they do with Wordle.

## **6. Implementation schedule**

Assuming our existing CriticalLink backend and mapping infrastructure are working:

| Task                              | Additional effort |
| --------------------------------- | ----------------- |
| Game mode toggle                  | 15 minutes        |
| Synthetic emergency overlays      | 30 minutes        |
| Mission definition schema         | 30 minutes        |
| Route selection and evaluation    | 45 minutes        |
| EIP evidence inspection           | 30 minutes        |
| Scoring engine                    | 30 minutes        |
| Mission completion screen         | 30 minutes        |
| Three sample missions and testing | 60 minutes        |
| **Total**                         | **4.5 hours**     |

These estimates assume existing routing and evidence services can be reused. I haven't inspected the current implementation to verify that assumption.

The game environment must also remain separate from operational CriticalLink data so that synthetic emergencies never become genuine alerts.

## **7. Which product should we pursue?**

For the hackathon, I would favour gamifying CriticalLink over starting Réidh from scratch.

- Less development effort.
- More reuse of existing code.
- A tangible, interactive demonstration for the judges.
- Meaningful use of satellite data.
- A compelling reason for people to use the application when there isn't an emergency.
- An educational purpose for EIP.

Perhaps the biggest weakness of an emergency application is that people rarely use it until they need it. Gamification addresses precisely that weakness.

Keep the original pitch:

**CriticalLink: Safe routes in emergencies.**

And add a second proposition:

**Practise finding safety before you need to.**

The game teaches people how to use CriticalLink. The operational application is there when the game stops being a game.
