# First engineering comparison for particlesimulation

Status is proposed for operator review. The accepted product scope is recorded in [decision 0001](0001-generic-engine.md).

## Choice and rationale

After the runnable MVP, use the single-gear case to test one design prediction against physical measurements. As a candidate, predict how changing fill level affects the mass collected at a specified outlet during a fixed number of revolutions. That exercises moving boundaries, free-surface transport and a gauge that an experimentalist can check by weighing a catch pot. Tank pressure and cylinder torque remain cheaper tests that isolate different error sources.

## Evidence needed

- The application owner identifies the decision, the smallest difference worth acting on and the allowable run time. The experimental owner identifies an accessible fixture or dataset, geometry, material properties, operating points, collection window, repeats and measurement uncertainty. Owners and access are open.
- Reserve a fill level or speed before tuning. Compare the predicted change with a simple baseline such as carrying the measured collection rate at the calibration point forward. Report absolute errors and uncertainty at the held-out condition. An inconclusive comparison is a valid result.
- If only measured torque is available, scope the first claim to torque and keep distribution validation open. Record which torque contributions the rig measures and which the model includes.
- For the same case, establish what an available reference solver or simpler correlation already predicts, with its setup cost and limitations. Use the M1 single-GPU result to price a resolution study and establish a practical envelope in spacing, time step, speed, viscosity, GPU memory and elapsed time. Pursue a second solver, film, air, refinement or acceleration when an observed error or cost can distinguish the extension from the baseline.

The operator still needs to choose the first observable and acceptable error. Experiment access, GPU capacity and agreement with measurements have yet to be demonstrated.
