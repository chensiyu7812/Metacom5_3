"""NAC v1 (PR #87): need-aware adaptive companion -- B implementation namespace.

Thin wrappers over the existing NAA assets (HistoryResolver/MemoryWriter/reader/OwnerIndex/CompanionAgent,
RC SkillProvider, runtime requests/runner/ledger/guards, native LoRA trainer, rl1v3 PPO pieces). Nothing in the
historical modules is modified; every new identity is versioned here.
"""
NAC_VERSION = 'nac-v1'
