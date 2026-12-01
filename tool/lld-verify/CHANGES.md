# lld_verify 1.1.1 changes

The release preserves the approved verifier and README byte for byte. The first seven patches turn the reviewed v1.0-derived tool and fixture scaffold into v1.1. Patches 08 and 09 are Claude's final changes on top of v1.1.

| Patch | Change |
| --- | --- |
| [01-python38.patch](patches/01-python38.patch) | Require Python 3.8+ at startup and use compatible streaming digest and suffix handling. |
| [02-resumable-fetcher.patch](patches/02-resumable-fetcher.patch) | Resume partial downloads in the verifier, handle a server returning HTTP 200 to a range request, and verify repository checksums. |
| [03-partition-coverage.patch](patches/03-partition-coverage.patch) | Record skipped partitions and name the missing package when FAT or initramfs tools are required. |
| [04-log-limits.patch](patches/04-log-limits.patch) | Expose the log size and time limits and include both in the cache key. |
| [05-verified-debuglink-fixture.patch](patches/05-verified-debuglink-fixture.patch) | Add the CRC-only positive case and the corrupt debug member rejection case. |
| [06-readme.patch](patches/06-readme.patch) | Document requirements, published Tizen inputs, verified debuginfo matching and scan outputs. Set the v1.1 version. |
| [07-regression-comparator.patch](patches/07-regression-comparator.patch) | Compare verdict, evidence and RPM ownership by ELF identity. |
| [08-timeouts-py38.patch](patches/08-timeouts-py38.patch) | Handle `socket.timeout` across supported interpreters, distinguish time and size limits, and leave timed-out reads uncached. Set the v1.1.1 version. |
| [09-readme-method.patch](patches/09-readme-method.patch) | Publish the reviewed verification method, command examples and evidence limitations. |

The archived review starts from a v1.0 script with SHA256 `1d453a0f6659802b255e7a92470a190fc98ac19ed528f1d9bd23b7346a4b6619`. Its initial audit corrections produced the reviewed base script with SHA256 `27170468c0be1865d86d1fce3076ef6af909262f6a74640012bb4eacea6ab4bd`. The release replay used that script with the original README and fixture scaffold, applied patches 01–07 in order, then applied patches 08 and 09 to the script and README. The replay reproduced all five final source files. [Replay transcript](../../results/2026-11-30-unified-074219/evidence/v111-patch-replay.log)

| Approved file | SHA256 |
| --- | --- |
| `lld_verify.py` | `9c3a55277b23f996e114e36c69da22161ddb94f3990672d8bd5ff08fff2f230b` |
| `README.md` | `e70b49883884e41e0f4e3d7b026fc41ba0acd4a8ab83b35dc05965e81150edd4` |
