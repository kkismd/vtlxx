/* #963 host observer, inserted before ExecuteInsn's interrupt check.
 * Samples host counters, registers and a RAM byte only; no target opcodes,
 * target cycle charge, target state change or emulated MMIO access. */
static unsigned enter, exitpc, depthaddr, initialized, active, seen, sp0, low, first, peak;
static unsigned long start;
if (!initialized) {
    if (sscanf(getenv("VTL963_WINDOW"), "%x,%x,%x", &enter,&exitpc,&depthaddr)!=3) abort();
    initialized=1;
}
if (!seen && !active && Regs.PC==enter) {
    active=1; start=TotalCycles; sp0=low=Regs.SP; first=peak=MemReadByte(depthaddr);
}
if (active) {
    unsigned depth=MemReadByte(depthaddr);
    if (Regs.SP<low) low=Regs.SP;
    if (depth>peak) peak=depth;
    if (Regs.PC==exitpc) {
        fprintf(stderr,"WINDOW %lu %u %u %u %u %u\n",TotalCycles-start,sp0,low,first,peak,depth);
        active=0; seen=1;
    }
}
