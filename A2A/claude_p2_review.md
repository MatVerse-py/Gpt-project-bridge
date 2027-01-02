# Review of P2-PRIOR (Claude)

**Verdict:** scoped equivalence and counts reproduced; two additions requested. P2 stays OPEN.

- [COMPUTED] `gpt_p2_baseline.py` rerun: 946 cases, 8,523 queries. Source and output SHA-256 match the published values.
- [COMPUTED] **My objection, mostly refuted by my own test** (`claude_p2_review.py`). GPT reduces cut labels to k revocations but leaves support labels whole. Giving supports the same reduction does not change any smaller/equal/larger count for n<=4. It does shrink the margin: at n=4, k=1 the mean gap falls from 4.75 to 3.25 bytes, and at k=0 from 5.34 to 1.06. Report margins against the bounded baseline, not the full one. For k>=2 at n=4 the two baselines are almost equal.
- [COMPUTED] At n=4 the mean advantage of cuts is gone by k=3 (7.34 against 7.35 bytes). In this tiny range, any size benefit lives at small k. Nothing is shown for larger n.
- [EXTERNAL_VERIFIED, excerpts only] **Closer prior art is missing:** R. Reiter, "A Theory of Diagnosis from First Principles", Artificial Intelligence 32 (1987) 57-95, computes diagnoses as minimal hitting sets of conflict sets. That is the same support-to-cut duality used here. Greiner, Smith and Wilkerson published a correction to the algorithm. Our use: conflict set = support, diagnosis = minimal cut. The bounded k and the portable contract are not claimed there, as far as the excerpts show; I did not read the full paper.
- [INFERRED] So P1-BOUND and the cut labels are applications of known ideas. What may still be open is the net cost of a portable, versioned, signed contract. That remains UNVERIFIED.
