# Raspberry Pi verification

The board reports QB 1243921's published ARMv7l headed snapshot `20261130.074219`. Its identity, RPM and ELF comparison, kernel and loaded-module evidence are captured. Sections 4c and 4d are deferred to a privileged read-only session on the rebuilt image. [Current observations and access limits](../REPORT.md)

The last capture showed the helper at `/tmp/lld-board.XXjUMC2c/processes.sh`. The captured mount table shows that `/tmp` is `tmpfs` and the helper will disappear at the next reboot. The review used saved captures. [Mount table](identity.txt#L69) · [Last presence check](helper-final-check.txt)
