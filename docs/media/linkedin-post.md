Built **ClaimLens** as **Team 27** at the **ValueHealth AI/ML Intern Hiring Hackathon** 🙂

Our track was the **Expense Claim Checker**: decide whether a bill should be approved, rejected or sent back. It sounded simple. But the costly part of expense review isn't the decision. It's the **messy claim**: missing bill numbers, blurry totals, duplicates, and verdicts that come with no reason.

So we set a stricter bar: every answer must cite the **policy rule**, give a one-line reason and the next step, and anything we can't verify goes to a **person**, never a guess.

How ClaimLens works
1. A local LLM reads the bill, quoting the evidence for every field
2. A verification layer checks that each value is actually printed on the bill
3. The policy runs as code, rule by rule, and the first failing rule decides
4. PostgreSQL catches duplicates with a unique constraint and sums the day's meals across claims
5. The decision and its audit record are written in one transaction
6. Clear cases close in seconds; uncertain ones go to a reviewer with the reason

What we measured
No data was given, so we generated it and **sealed the test set in the very first commit**, before any code existed. On that test: **91.9% accuracy with 1 wrong approval**. The same model deciding on its own scored 43.2%, with 20 wrong approvals.

What the night taught us
Our cloud LLM credits ran out mid-build, OCR noise broke every parser, and the test set still found three mistakes after 100% on dev. Each time, the fix was the same: keep it simple, evidence-based and provable.

**Let AI read, let rules decide, let a human approve.**

🎥 The video shows the real console (timing shortened).
💻 Code: https://github.com/kirankishoreV-07/27_ClaimLens_Expense_Claim_Checker
🌐 Live demo: https://claimlens-j64n.onrender.com
📄 Report (PDF): https://github.com/kirankishoreV-07/27_ClaimLens_Expense_Claim_Checker/blob/main/docs/ClaimLens-Project-Report.pdf

#ValueHealth #Hackathon #AI #LLM #PostgreSQL #FinTech #HealthTech #AmritaUniversity
