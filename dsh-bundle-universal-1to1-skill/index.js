// Universal 1-to-1 Skill bundle — Host plugin entry.
// Capability is declared declaratively via cordis.patch.yml (agent preset).
// This entry satisfies the bundle export contract without runtime side effects.
export function apply(ctx, config) {
  // No runtime registration needed; the agent preset loads dsh-skill-filesystem
  // with the bundled skill JSONL on every session that selects this preset.
  return () => {};
}
