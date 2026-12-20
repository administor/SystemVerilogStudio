#!/bin/bash
# Verify all 7 named UVM tests of 10x-Engineers/verilator-uvm-apbuart.
# NO project source is modified; this only drives the already-built simv
# (built by build_verilator.sh) with z3 on PATH (toolchain).
cd "$(dirname "$0")"
export PATH="/cygdrive/c/Users/AI/WorkBuddy/Claw/z3_build/z3src/build:/usr/local/bin:/usr/bin:/bin:$PATH"
SIM="./apb_uart_obj_dir/apb_uart_simv"
LOG="/tmp/verify_all.log"
: > "$LOG"
TESTS="apbuart_config_test apbuart_rec_drv_test apbuart_rec_readreg_test apbuart_data_compare_test apbuart_parity_error_test apbuart_frame_error_test apbuart_free_error_test"
pass=0; fail=0; to=0
for t in $TESTS; do
  echo "=== $t ===" | tee -a "$LOG"
  out=$(timeout 7200 "$SIM" +UVM_TESTNAME=$t 2>&1)
  ec=$?
  if [ "$ec" = "124" ]; then
    echo "TIMEOUT $t (>$((7200/60)) min)" | tee -a "$LOG"
    to=$((to+1)); continue
  fi
  err=$(echo "$out" | grep -oE "UVM_ERROR *: *[0-9]+" | tail -1 | grep -oE "[0-9]+$")
  fat=$(echo "$out" | grep -oE "UVM_FATAL *: *[0-9]+" | tail -1 | grep -oE "[0-9]+$")
  summ=$(echo "$out" | grep -c "UVM Report Summary")
  if [ "$ec" = "0" ] && [ "$err" = "0" ] && [ "$fat" = "0" ] && [ "$summ" -ge 1 ]; then
     echo "PASS  $t" | tee -a "$LOG"
     pass=$((pass+1))
  else
     echo "FAIL  $t (exit=$ec err=$err fatal=$fat summary=$summ)" | tee -a "$LOG"
     fail=$((fail+1))
  fi
done
echo "===================" | tee -a "$LOG"
echo "TOTAL PASS=$pass FAIL=$fail TIMEOUT=$to / 7" | tee -a "$LOG"
