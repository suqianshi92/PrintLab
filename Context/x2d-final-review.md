# Final manufacturing review

This file retains its existing name for compatibility. Use the review for any supported machine, assessing only the hardware it actually has. Record the result in `Templates/Project/Review/x2d-final-review.md` after modeling and before approval of a specific slice.

1. Check the confirmed appearance, interfaces, handling and surface requirements against the actual model.
2. Verify the installed nozzle(s), material identities, feeder/external-spool paths, plate and slicing profiles.
3. Compare orientation, part/plate splits, support contact and removal access, bridge paths and material changes within layers.
4. Evaluate multiple nozzles, dissimilar support or local layer settings only when compatible hardware/materials are present and a concrete benefit is expected.
5. Slice promising candidates and compare all plates, startup, main/support/purge material, changeovers and post-processing. State when human waiting time is unknown. A simple short job may need only a brief reason why more optimization is not useful.
6. Save the chosen alternative, source/slice hashes, estimated gains, preserved quality constraints and remaining physical checks.

Use evidence from the actual device and job. Single- and multiple-nozzle tradeoffs differ; multiple nozzles do not imply that every part benefits from multiple materials. Review completion does not authorize printing.
