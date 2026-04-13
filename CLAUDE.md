# CLAUDE.md - Rules for this project

## CRITICAL: Validate everything before declaring done
- NEVER say something is "fixed" or "done" without testing it yourself
- After every code change, run a real test and show the output
- If you can't test it (e.g. UI change), say "needs manual verification"
- If a test fails, fix it and test again before telling the user

## NEVER reset output_dir
- When resetting video status, ONLY change status field
- NEVER set output_dir=NULL — it destroys resume capability

## One video at a time
- The scheduler must only generate 1 video at a time
- Simple check: if ANY video has status='generating', don't launch another

## Database updates from threads
- ALWAYS use sqlite3 directly in threads, never Flask SQLAlchemy
- ALWAYS snapshot ORM values before passing to threads

## Ollama management
- Kie.ai API replaces local Wan for animation — no need to kill/restart Ollama
- KIE_API_KEY must be in environment for animation to work
