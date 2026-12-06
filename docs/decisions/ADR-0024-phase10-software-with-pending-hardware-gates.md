# ADR-0024: Phase 10 software work while Phase 8 and 9 gates are pending

The owner authorized independent Phase 10 development from stable `main` while
the Phase 8 external GPU and Phase 9 multi-GPU gates remain pending. This is a
sequencing exception only: it does not change their requirements, thresholds or
reports.

Phase 10 fails closed. A runtime name, executable, help text, or detected
feature is not proof that speculation, caching or attention acceleration is
usable. Standard decoding remains the baseline unless exact runtime/model
compatibility and real quality-preserving benefit are recorded.

No Phase 8 tester assets are changed. GPU-specific techniques remain unknown
until their own evidence exists. The original Phase 10 end-to-end acceleration
and fallback gate is retained.
