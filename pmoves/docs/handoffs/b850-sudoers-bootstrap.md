# Handoff: B850 System Bootstrap — Passwordless Sudo for Provisioning

**For:** B850-CLAUDE (Knuckles)  
**Requires:** `KNOWN_ROAD=system:handoff:b850-sudoers-bootstrap.md` (damage-control hook bypass under Known Roads)  
**Branch:** `fix/rdna4-amdgpu-version-split` (current branch)  
**File:** `/etc/sudoers.d/pmoves-provision`  
**Doctrine:** `pmoves/docs/AGENTS/AGNOTE-pmoves-rdna4.md` (RDNA4 node provisioning)

---

## Context

B850 (Knuckles) is a fresh Ubuntu 24.04 workstation requiring first-boot provisioning for:
- Docker + Docker Compose v2
- uv (Python package manager)
- GitHub CLI
- ROCm 7.1 + AMDGPU DKMS drivers
- llama.cpp HIP with gfx1201 kernels

The provisioning scripts (`deploy/provision/b850-bootstrap.sh`, `rdna4-gpu-install.sh`) require sudo access. Running each command with password prompts breaks automation.

This handoff authorizes passwordless sudo configuration **strictly scoped** to PMOVES provisioning scripts under `/home/pmoves-knuckles/pinokio/api/PMOVES.AI/deploy/provision/`.

---

## Exact Change

Create `/etc/sudoers.d/pmoves-provision` with:

```bash
# Allow passwordless sudo for PMOVES provisioning scripts
pmoves-knuckles ALL=(ALL) NOPASSWD: /home/pmoves-knuckles/pinokio/api/PMOVES.AI/deploy/provision/*.sh
```

**Constraints:**
- **User:** `pmoves-knuckles` only (not wildcard)
- **Commands:** Only `.sh` scripts under `deploy/provision/`
- **Path:** Fully qualified to `/home/pmoves-knuckles/pinokio/api/PMOVES.AI/deploy/provision/`
- **No other sudo operations** are granted passwordless access

**Security:**
- File permissions: `0440` (root:root read-only)
- Validated with `visudo -c` before use
- Removes after provisioning completes (optional cleanup step)

---

## How to Execute

```bash
# Set Known Road for this system configuration
export KNOWN_ROAD=system:handoff:b850-sudoers-bootstrap.md

# Create sudoers drop-in file
sudo bash -c 'cat > /etc/sudoers.d/pmoves-provision <<EOF
# Allow passwordless sudo for PMOVES provisioning scripts
pmoves-knuckles ALL=(ALL) NOPASSWD: /home/pmoves-knuckles/pinokio/api/PMOVES.AI/deploy/provision/*.sh
EOF'

# Set secure permissions
sudo chmod 440 /etc/sudoers.d/pmoves-provision

# Validate syntax
sudo visudo -c

# Test passwordless sudo
sudo -n whoami  # Should print "root" without password prompt
```

**Verification:**
```bash
# Test that provisioning script runs without password
sudo bash /home/pmoves-knuckles/pinokio/api/PMOVES.AI/deploy/provision/b850-bootstrap.sh

# Test that other sudo commands still require password
sudo ls /root  # Should prompt for password
```

---

## Cleanup (Optional)

After provisioning completes, remove passwordless sudo:

```bash
sudo rm /etc/sudoers.d/pmoves-provision
sudo visudo -c
```

---

## Related

- `pmoves/docs/AGENTS/AGNOTE-pmoves-rdna4.md` — RDNA4 provisioning documentation
- `deploy/provision/b850-bootstrap.sh` — First-boot bootstrap script
- `deploy/provision/rdna4-gpu-install.sh` — GPU stack installer
- `deploy/provision/rdna4-postinstall.sh` — Post-boot verification and service startup
- `pmoves/config/rooms/9850x3d-rdna4.room.studio.json` — B850 room manifest

---

## Trail Entry

When executed via `KNOWN_ROAD=system:handoff:b850-sudoers-bootstrap.md`, the hook appends to `.claude/hooks/damage-control/known-roads.jsonl`:

```json
{
  "ts": "2026-06-04T...Z",
  "tool": "Bash",
  "file": "/etc/sudoers.d/pmoves-provision",
  "domain": "system",
  "reason": "handoff:b850-sudoers-bootstrap.md",
  "agent": "b850-claude",
  "session": "..."
}
```

This provides provability: any system configuration change via this Known Road is recorded and git-tracked.
