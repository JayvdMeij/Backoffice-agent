# 0017. The model answers from the knowledge base, and code writes the rest

- Status: Accepted
- Date: 2026-12-24

## Context

A reply to a customer can cost money: a price, a date or an admission of guilt that nobody agreed to. The text of the email comes from outside, and may try to get exactly that.

## Decision

**One agent reads, code decides and writes most of the reply.** The agent lists every separate question with its kind and the details that are given. For a question that the knowledge base answers, it writes the answer with quotes. Code does the rest:

| The email has | The reply |
|---|---|
| A question that the knowledge base answers | the answer |
| A price request, order or request for work | a fixed sentence that we received it, and a question for what is missing |
| An urgent breakdown | a fixed sentence to call the breakdown service, about nothing else |
| A complaint or claim | a fixed sentence that we received it, about nothing else |
| A question that is not in the knowledge base | "a colleague will get back to you", or no reply when there is nothing else |
| Another language than Dutch or English | no reply, a person has to do it |
| Spam, or nothing asked | no reply |

- **An answer needs evidence.** Every quote must be in the knowledge base. An answer with a number that is not in the article it quotes, or with a link or address, is refused. The question then goes to a person.
- **Which details are missing is a list in code**, per kind of question. An article can need details too, such as the serial number for a spare part. The agent only says what is given.
- **The knowledge base is a part of the prompt**, like the company profile. It is small and it is ours, so it does not need a search or a data block.
- **Approval saves a draft email.** A person opens it, can change it and sends it. The address is the sender in the email, never something the model wrote.

Jay chose the rules for prices, breakdowns, complaints, languages and half-known emails, and checked the rules of the made-up company.

## Alternatives

- **Let the model write the whole reply.** More natural, but then every sentence needs a check, and we cannot check a promise by looking for a quote.
- **A second model that checks the reply.** It reads the same outside text, so it can be tricked in the same way.
- **Search in the knowledge base first.** Needed when it no longer fits in a prompt. With 15 short articles it only adds a place to go wrong.

## Consequences

Replies sound alike. Code cannot see whether a real quote supports the answer, nor a number that is written as a word. A reviewer has to read the answer next to its source.

A change to the knowledge base changes the prompt, so the evals need a live run.
