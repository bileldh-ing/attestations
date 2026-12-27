"""Mesure le coût Argon2id sur la machine cible (objectif indicatif : 100–500 ms)."""
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from services.security import ARGON2_MEMORY_KIB, ARGON2_PARALLELISM, ARGON2_TIME_COST, hash_password, verify_password  # noqa: E402

start = time.perf_counter()
digest = hash_password("Benchmark-Password-2026!")
middle = time.perf_counter()
verify_password(digest, "Benchmark-Password-2026!")
end = time.perf_counter()
print(f"Argon2id m={ARGON2_MEMORY_KIB} KiB t={ARGON2_TIME_COST} p={ARGON2_PARALLELISM} : "
      f"hachage {1000 * (middle - start):.0f} ms, vérification {1000 * (end - middle):.0f} ms")
