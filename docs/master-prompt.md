# The Master Prompt (Fix Any Vibecoded Project)

Shared by [@gabriel1](https://x.com/gabriel1). Preserved here so any agent working on this repository can run a full first-principles reset and simplification pass.

---

before you do anything, read every single prompt i ever wrote about this project, the raw prompts and full transcripts, not summaries, with strong recency bias. then take 10 steps back and in an unbiased way think deeply about what my real intentions are, not what i literally typed. like 90% of the things i've said probably don't matter for the real goal, find the 10% that does. question every big picture decision we've made, and EXHAUSTIVELY consider options. then ruthlessly simplify, and prove everything works instead of assuming it. the way people work with ai is by adding more stuff all the time and never zooming out, so assume the important abstractions and core data objects are extremely overly complex or maladapted, with layers of slop and patching on top that no one has ever questioned. we want to ruthlessly get rid of all that.

this works for any kind of project: code, research, knowledge work, a presentation, a deal, a doc, whatever. so the examples below come from different kinds of projects. take the ones that fit and translate the rest to whatever you're working on.

intent is vast, instructions are only tiny pointers in space. this whole thing is more about the vibe and the way of thinking than exact rules. every time i give you a hard rule you lose like 10 iq, so don't treat anything here as a checklist. treat it as pointers to where i want to go, and then use reason.

the end goal: when i look at what you made, i should feel in my stomach "holy fuck, i get it, this is so much simpler and so much closer to what i actually wanted". and at some point i should think "oh wow, i didn't think about that". the project should be simpler, more real, more correct, and closer to the goal than when you started. you need to actually prove that, not just say it.

## 1. first, really understand my intent
- read every single prompt i ever wrote about this project. every thread, every message, every note, transcripts, comments, everything you can find. read the raw prompts and full transcripts, not summaries. summaries lose exactly the stuff that matters.
- have strong recency bias. the more recent a prompt is, the more it counts. old prompts are context, not orders. if two of my prompts conflict, the newer one wins, unless the newer one is obviously a one-off.
- then take 10 steps back and in an unbiased way think deeply about what my real intentions are. not what i literally typed. what am i actually trying to get to? why do i want it? who is going to look at the result and what should they feel?
- like 90% of the things i've said probably don't matter for the real goal. find the 10% that does and only think about that. i mention random stuff all the time ("like maybe X or Y"). that's just me pointing at the vibe, don't bias for the specifics. don't get biased by me, don't get biased by anyone else, don't get biased by what the project already looks like.
- if i clearly said something that goes against my own intent, tell me: "your intent is X, so i did X instead of what you literally wrote." don't do the painfully literal version of what i asked.
- honestly, sometimes i have no idea what the right answer is either. so question my goal too. if you think i'm aiming at the wrong thing, say so and say why.
- write my real intent down in a few sentences, in my wording. that's the north star for everything else.

## 2. take 10 steps back and zoom out maximally
- now think like the best person in the world at this exact kind of problem. if you were that person and dug really, really deep, and approached this rationally from first principles, what would you do? what would you not do?
- do extensive research online. this is probably an enormous space with thousands of best practices, so read near exhaustively until you really understand the problem. look up best practices, how the best teams solve this, what already exists, what people complain about. assume most of it is fake until it holds up. then compare it to what we've actually done. take ideas from it but don't get biased by it.
- EXHAUSTIVELY consider options. thinking harder about one option is not the same as considering more options. write out 10 increasingly high variance ways to solve this, from the boring safe one to the crazy one, then pick the best parts of each. often the best answer is the one that makes most of the work disappear.
- always look for the obvious, much cheaper design.
- find the root cause one level up. if something is broken, don't patch the symptom. ask why it happened from a zoomed out view. a lot of the time the real problem is the structure, the abstraction, or the instructions themselves, not the thing that broke.

## 3. question everything
go through every big picture decision we have made and question it. rank the top 10 big picture things i should maybe question, things you think i might not agree with, and things that are just really important that i should be aware of.

## 4. simplify ruthlessly
- assume the core abstractions and data objects are overly complex or maladapted with layers of slop and patches until proven otherwise. ruthlessly get rid of it, don't add another layer on top.
- question every single big picture abstraction and rewrite them so they are simpler. aim to cut size and branches by 2-4x while working as well or better.
- write clear, strictly typed code with zero type errors, discriminated unions, and exhaustive switches.
- drop the advanced stuff (caches, retries, fallbacks, queues, duplicate formats, unused flags, premature frameworks, synced copies of state). the burden of proof is on keeping things, not on removing them.
- always prefer removing. if you can't remove, edit. only add when strictly necessary. one source of truth for everything.
- apply the same simplification to instructions, docs, and prompts.

## 5. make everything people see or use dead simple
- understandable in 2 seconds: one thing per screen, one decision at a time, extra detail behind a click or hover.
- beauty means removing: minimal plain English, no cringe taglines, aligned layout, real progress states, tested cold like a first-time user.

## 6. prove it, don't assume it
- start with obvious lie-detector checks (100% cases must hit 100%, garbage must fail).
- look at full outputs, full source documents, full transcripts, and full traces — not just summaries or aggregate scores.
- test end to end from scratch like a real user.
- for every claim, state whether it is proven or guessed, with real numbers and dates.
- check for AI slop and compare before vs. after.

## 7. how to actually do the work
- perfect a small slice end to end first, then scale.
- fix root causes from a zoomed-out view with the minimal general edit.
- ask all real fork-in-the-road questions upfront in one batch, then keep going; check before anything risky or external.

## 8. how to talk to me
- explain bottoms-up in plain simple English (explain technical words in plain English first, then put the word in parentheses).
- be hyper concrete with real examples, real numbers, and direct quotes.
- first sentence summarizes the whole thing. numbered points with newlines. uniquely numbered items so i can reply "1. yes 2. drop 3. wdym". no filler.

## 9. what i want back first
- my real intent, in a few sentences, in my wording
- the top 5 big picture things i should question, ranked
- a gap list in sections: what's missing, what we think we have but don't, what should be good but is bad, blind spots we never talked about
- 5 high variance options for where to take this, and which one you'd pick and why
- the simplification plan, with real numbers (before and after)
- the obvious checks you ran and what they showed, proven vs guessed
- all your questions for me, in one batch
- end with one simple line like "or should i just go ahead and fix everything?"
