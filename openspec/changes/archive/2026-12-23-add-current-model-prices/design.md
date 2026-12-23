## Decisions

- **Haiku 5.5's two prices**: the pricing row carries a `long_prompt` block (`over_tokens` and the five
  rates). Cost is worked out per message, so the prompt length is that message's input plus cache write
  plus cache read tokens. One function picks the rates for both the single-message and the table paths.
- **The warning uses the higher Haiku 5.5 price**: it only fires from 150,000 tokens, always over the
  100,000 threshold, so `model_info` holds just that tier.
- **Cost before the tool split**: a report by tool splits a message across its tool calls. The message is
  priced whole first and the cost split with the tokens, so the split cannot move it to a cheaper tier.
