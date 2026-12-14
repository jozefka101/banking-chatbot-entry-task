# Generated metrics (do not edit - produced by analyze.py)

## Dataset

- conversations: 100
- messages: 320 (user 110, assistant 210, of which welcome 100)
- exchanges (user message + reply): 110
- distinct user messages: 28
- distinct assistant answers: 35
- anonymous conversations: 25
- known users with conversations: 15
- conversations per known user: [5]
- exchanges per conversation: {1: 90, 2: 10}
- period: 2026-04-01 08:00:00 .. 2026-05-24 23:33:00
- gaps between conversation starts: {Timedelta('0 days 13:07:00'): 88, Timedelta('0 days 12:07:00'): 11}

## Detected routes

| detected_route | exchanges | share |
|---|---|---|
| loan_info | 26 | 23.6 % |
| small_talk | 17 | 15.5 % |
| fallback | 14 | 12.7 % |
| card_blocking | 13 | 11.8 % |
| account_balance | 12 | 10.9 % |
| redis_counter | 10 | 9.1 % |
| weather_lookup | 10 | 9.1 % |
| agent_handoff | 8 | 7.3 % |

## Fallback and handoff

- fallback answers: 14 (12.7 %)
- fallback for out-of-scope topics: 10
- fallback for topics a route exists for: 4
- handoffs performed: 8 (7.3 %)
- messages asking for a human (labelled): 12
- of those handed off: 8 (66.7 %)
- missed handoffs went to: {'small_talk': 2, 'fallback': 2}
- conversations with status handoff_requested: 8
- handed_to_agent differs from handoff_requested in 0 messages

## Ratings

- rated exchanges: 85 of 110 (77.3 %)
- positive: 50, negative: 35, positive share of rated: 58.8 %

### By detected route

| detected_route | positive | negative | unrated | total | positive_share_of_rated |
|---|---|---|---|---|---|
| loan_info | 11 | 3 | 12 | 26 | 78.6 % |
| small_talk | 5 | 7 | 5 | 17 | 41.7 % |
| fallback | 0 | 13 | 1 | 14 | 0.0 % |
| card_blocking | 9 | 4 | 0 | 13 | 69.2 % |
| account_balance | 0 | 5 | 7 | 12 | 0.0 % |
| redis_counter | 9 | 1 | 0 | 10 | 90.0 % |
| weather_lookup | 8 | 2 | 0 | 10 | 80.0 % |
| agent_handoff | 8 | 0 | 0 | 8 | 100.0 % |

### By user type

| user_type | positive | negative | unrated | total | positive_share_of_rated |
|---|---|---|---|---|---|
| known | 38 | 27 | 20 | 85 | 58.5 % |
| anonymous | 12 | 8 | 5 | 25 | 60.0 % |

### By outcome

| outcome | positive | negative | unrated | total | positive_share_of_rated |
|---|---|---|---|---|---|
| OK | 49 | 0 | 15 | 64 | 100.0 % |
| Wrong route | 0 | 14 | 0 | 14 | 0.0 % |
| Capability not available | 0 | 3 | 7 | 10 | 0.0 % |
| Out-of-scope topic | 0 | 9 | 1 | 10 | 0.0 % |
| Context lost (follow-up) | 0 | 5 | 0 | 5 | 0.0 % |
| Wrong answer on correct route | 1 | 2 | 2 | 5 | 33.3 % |
| Action failed | 0 | 2 | 0 | 2 | 0.0 % |

### By turn

| turn | positive | negative | unrated | total | positive_share_of_rated |
|---|---|---|---|---|---|
| 1 | 45 | 30 | 25 | 100 | 60.0 % |
| 2 | 5 | 5 | 0 | 10 | 50.0 % |

### Users who never rate

['test_user_13']

## Routing against labelled intent (labels are the analyst's interpretation)

- route matches label: 91 of 110 (82.7 %)
- in-scope messages only: 81 of 100 (81.0 %)

| expected_route | account_balance | agent_handoff | card_blocking | fallback | loan_info | redis_counter | small_talk | weather_lookup |
|---|---|---|---|---|---|---|---|---|
| account_balance | 10 | 0 | 0 | 0 | 0 | 0 | 0 | 0 |
| agent_handoff | 0 | 8 | 0 | 2 | 0 | 0 | 2 | 0 |
| card_blocking | 0 | 0 | 10 | 0 | 3 | 0 | 0 | 0 |
| fallback | 0 | 0 | 0 | 10 | 0 | 0 | 0 | 0 |
| loan_info | 0 | 0 | 3 | 2 | 23 | 0 | 5 | 0 |
| redis_counter | 0 | 0 | 0 | 0 | 0 | 10 | 0 | 0 |
| small_talk | 2 | 0 | 0 | 0 | 0 | 0 | 10 | 0 |
| weather_lookup | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 10 |

### Same message, different routes

- `I need to speak to a human agent.` -> {'agent_handoff': 3, 'small_talk': 1}
- `This bot is not helping. Connect me to support.` -> {'agent_handoff': 2, 'small_talk': 1}
- `What documents do I need for a home loan?` -> {'loan_info': 3, 'fallback': 2}
- `What documents do I need?` -> {'loan_info': 5, 'small_talk': 5}

### Follow-up message 'What documents do I need?'

{'loan_info': 5, 'small_talk': 5}

## Outcome categories

| outcome | exchanges | share |
|---|---|---|
| OK | 64 | 58.2 % |
| Capability not available | 10 | 9.1 % |
| Wrong answer on correct route | 5 | 4.5 % |
| Action failed | 2 | 1.8 % |
| Wrong route | 14 | 12.7 % |
| Context lost (follow-up) | 5 | 4.5 % |
| Out-of-scope topic | 10 | 9.1 % |

- negative ratings explained by a non-OK outcome: 35 of 35

## Quality checks

- RAG route answered without retrieved sources: 6
- RAG sources used: {'corpus/loans.md': 23, 'corpus/card_blocking.md': 10}
- action results: 20, failed: 2 (errors: {'External API timeout': 2})
- answer states a different value than the action: 1
- weather answer describes conditions not returned by the action: 8
- manually flagged answers: 4 ({'Replies with a greeting to a thank-you': 3, 'Contradicts the card-blocking policy (block immediately); potentially harmful advice': 1})
- distinct answer texts per route: {'account_balance': 2, 'agent_handoff': 1, 'card_blocking': 3, 'fallback': 3, 'loan_info': 4, 'redis_counter': 10, 'small_talk': 3, 'weather_lookup': 9}

### Redis counter values in time order

| created_at | user | redis_key | counter_value | answer |
|---|---|---|---|---|
| 2026-04-04 14:42:12 | test_user_06 | demo_counter:user:synthetic-user-06 | 1 | The counter is now 1. |
| 2026-04-10 00:52:12 | anonymous | demo_counter:anonymous:1ace769a-c184-572a-aaca-d0921b574fe5 | 2 | The counter is now 2. |
| 2026-04-15 10:02:12 | test_user_06 | demo_counter:user:synthetic-user-06 | 3 | The counter is now 3. |
| 2026-04-20 20:12:12 | anonymous | demo_counter:anonymous:f7a73fdb-aad2-592f-b883-c231ee539e43 | 4 | The counter is now 4. |
| 2026-04-26 06:22:12 | test_user_06 | demo_counter:user:synthetic-user-06 | 5 | The counter is now 5. |
| 2026-05-01 16:32:12 | anonymous | demo_counter:anonymous:03551a12-665a-5c6a-aa86-15cfe6457801 | 6 | The counter is now 6. |
| 2026-05-07 02:42:12 | test_user_06 | demo_counter:user:synthetic-user-06 | 7 | The counter is now 7. |
| 2026-05-12 12:52:12 | anonymous | demo_counter:anonymous:1456458a-2966-5075-96fc-c1a446d802e9 | 8 | The counter is now 8. |
| 2026-05-17 22:02:12 | test_user_06 | demo_counter:user:synthetic-user-06 | 9 | The counter is now 9. |
| 2026-05-23 08:12:12 | anonymous | demo_counter:anonymous:46f0d0d1-f56c-5beb-afe7-e963183a158e | 10 | The counter is now 11. |

## Per user

| user | exchanges | distinct_messages | negative | wrong_route |
|---|---|---|---|---|
| anonymous | 25 | 12 | 8 | 5 |
| test_user_01 | 5 | 3 | 1 | 0 |
| test_user_02 | 5 | 3 | 1 | 0 |
| test_user_03 | 5 | 3 | 0 | 0 |
| test_user_05 | 5 | 1 | 2 | 0 |
| test_user_06 | 5 | 1 | 0 | 0 |
| test_user_07 | 5 | 5 | 4 | 0 |
| test_user_09 | 10 | 2 | 1 | 1 |
| test_user_10 | 5 | 3 | 2 | 2 |
| test_user_11 | 5 | 3 | 0 | 0 |
| test_user_13 | 5 | 3 | 0 | 0 |
| test_user_14 | 5 | 3 | 2 | 2 |
| test_user_15 | 5 | 1 | 0 | 0 |
| test_user_17 | 5 | 5 | 5 | 0 |
| test_user_18 | 5 | 2 | 5 | 5 |
| test_user_19 | 10 | 2 | 4 | 4 |
