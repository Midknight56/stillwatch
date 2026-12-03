# Stillwatch policy 0.1

`roles.policy` adds the Stillwatch types to a policy collected from the matching boot image. Keep the generated base and compiled images in a separate WSL build folder. The build script expects base policy types from the kit image with SLM and Python enabled. The stock image uses the separate launch path.

In an empty WSL build folder, make an open image to collect the base policy. Use a public key for the disposable guest. The open image is for collection only.

```bash
source ~/qnx800/qnxsdp-env.sh
mkqnximage --noprompt --type=qemu --boot-mode=qemu --graphics=no \
    --python=yes --slm=yes --secpol=open --ssh-ident="$public_key"
```

Boot that image from its `output` directory with `QVM_IMG` set. Once the guest services are up, collect `/dev/secpolgenerate/policy` through the root connection. Take the guest down. Then use the collected text from the Stillwatch checkout.

```bash
bash policy/build-image.sh "$base_policy" "$secure_build_dir" "$public_key"
```

Check that `secpol -Q` reports an active policy on the new guest. Use the typed release command. Run the stock test on a separate stock guest. The base image needs the live pose package before running real inference.

The kit image used in T6 has the private frame reader and a fixed test pose result. It exercises the release role rules and recovery.

```bash
SW_TEST_MACHINE=stillwatch-g5-2 SW_T6_MODE=typed SW_T6_POSE=fixture \
    SW_T6_WEB_REF=9b842e7 QVM_IMG="$secure_build_dir/output" \
    SW_T6_IMAGE_KEY="$private_key" bash tests/target/t6-recovery.sh
```
