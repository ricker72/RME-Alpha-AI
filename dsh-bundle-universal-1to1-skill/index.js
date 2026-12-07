// Universal 1-to-1 Skill bundle - host plugin entry.
// The capability is declared declaratively in cordis.patch.yml, which mounts
// an isolated dsh-skill-filesystem provider for the bundled skill. This entry
// satisfies the bundle export contract without runtime side effects.
export function apply(ctx, config) {
  // No runtime registration needed. The patch's skill provider discovers
  // skills/universal-1to1-skill-builder-git-branch/SKILL.md.
  return () => {};
}
