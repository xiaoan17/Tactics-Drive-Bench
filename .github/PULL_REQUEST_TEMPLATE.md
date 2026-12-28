## What does this PR add?

- Model / method name:
- Model kind (`llm_api` / `local_llm` / `local_nn` / `rule`):
- Coverage (`permitted` 17 scenes?):

## Verification

- [ ] `python3 -m unittest discover -s tests -v` passes locally
- [ ] `python3 tools/verify_public_pack.py` passes locally (traces replay + CLS* + cost match)
- [ ] `python3 -m tactics_bench build-leaderboard` was run and `docs/data/` changes are committed
- [ ] Raw LLM prompt/response logs are included under `outputs/` (if API model), with no API keys
