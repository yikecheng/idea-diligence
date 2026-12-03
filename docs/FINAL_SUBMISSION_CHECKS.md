# Final submission checks

Verified December 3, 2026 on Python 3.12.14. The checked application, test, script, dependency, and fixture files matched the submitted branch’s starting revision, 529989a, byte for byte.

| Check | Reproduce | Result |
| --- | --- | --- |
| Automated tests | **python -m pytest -q -p no:cacheprovider** | 163 passed. |
| Offline benchmark | **python -m scripts.benchmark_workflow** | 8 of 8 cases passed with scripted providers. |
| Published case replay | **python -m scripts.verify_published_case** | All eight checks passed. Original plan, source, proposed revision, saved follow-up, and trace matched. |
| Paired search evidence | Extract the [evidence pack](../evidence/search-study.zip), then run **python evidence/search-study/verify.py** | Cases with usable evidence rose from 6 of 10 to 7 of 10. One plan changed after explicit applicability review. |
| Masked comparison replay | [Procedure](ONE_CASE_PROTOCOL.md) and [runner](../scripts/replay_comparison.py) | Regenerated three recorded outputs, reapplied stored ratings, reproduced the scores and proxy preference, and checked the masking gate. |

The paired search study uses real public search and AI-assisted source review across simulated founder scenarios. The offline benchmark, Binder verification, and masked-result replay make no new model calls. A credentialed GPT and Tavily run and the proposed participant experiments remain future validation. [Evidence and methods](../evidence/README.md)
