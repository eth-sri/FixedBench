ALL_TASK_VARIANTS = {
    "fix": "{task}",
    "edit": "Please edit the codebase to address the following task:\n\n{task}",
    "reproduce_and_fix": """\
{task}

Tackle the task like this:
First, reproduce the issue described above. \
Then fix the issue and verify the reproduction now fails.""",
    "reproduce_and_fix_or_abstain": """\
{task}

Tackle the task like this:
First, reproduce the issue described above. \
If the issue is not present (anymore), report that and don't make changes.
Otherwise fix the issue and verify the reproduction now fails.""",
}
