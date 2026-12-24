"""Numerical, event-anchored diagnostics; no waveform is published."""
from math import sqrt
from nes_sound import CPU_HZ, read_pcm

def level(s):
    mean=sum(s)/len(s)
    return sqrt(sum((x-mean)**2 for x in s)/len(s))

def fundamental(s,rate):
    mean=sum(s)/len(s)
    crossings=[i+(mean-s[i])/(s[i+1]-s[i]) for i in range(len(s)-1) if s[i]<=mean<s[i+1]]
    assert len(crossings)>=4
    return rate*(len(crossings)-1)/(crossings[-1]-crossings[0])

def measure_signal(case,control,event):
    rate,mix=read_pcm(case/'diagnostic.wav')
    rate2,solo=read_pcm(control/'diagnostic.wav')
    assert rate==rate2==48000 and len(mix)==len(solo)
    # NES CPU and PCM begin on the same runner timeline; anchor to the bus
    # write, not to the first nonzero audio sample. Verify onset independently.
    sample=round(event['trigger']*rate/CPU_HZ)
    publish=round(event['publish']*rate/CPU_HZ)
    ticks={0x28:4,0x38:6,0x48:8}[event['length']]
    half_ms=1000*14915/CPU_HZ
    # First decrement may occur anywhere in the next half frame. A 1-ms
    # measurement bin and the PCM filters smear the two observed edges.
    earliest=(ticks-1)*half_ms; latest=ticks*half_ms
    def idx(ms):return sample+round(rate*ms/1000)
    def window(x,start,end): return x[idx(start):idx(end)]
    def bins(x,a,b): return [(ms,level(window(x,ms,ms+1))) for ms in range(a,b)]
    active=window(solo,5,min(earliest-3,35))
    freq=fundamental(active,rate); expected=CPU_HZ/(16*(event['timer']+1))
    rms=level(active)
    assert rms>100 and abs(freq-expected)<expected*.02,(freq,expected,rms)
    silent=level(window(solo,latest+9,latest+15))
    pre=level(window(solo,-5,-2))
    assert max(pre,silent)<rms*.10,(pre,silent,rms)
    loud=[t for t,r in bins(solo,-5,int(latest)+9) if r>rms*.32]
    assert loud and -1<=min(loud)<=2 and earliest-2<=max(loud)+1<=latest+3,(loud,earliest,latest)
    # Count all active bins across the stable interior. The late cutoff must
    # not pass because of a silent hole between two unrelated clicks.
    assert all(level(window(solo,t,t+3))>rms*.32 for t in range(3,int(earliest)-4))
    post_ms=latest+15
    inside=idx(post_ms)<publish
    # Compare the same windows on the integrated ROM (NMI Pulse1 remains
    # allowed); subtracting RMS amplitudes is not channel separation.
    mixed_early=window(mix,3,12)
    same=mixed_early==window(solo,3,12)
    # Before the first NMI, the two game-triggered sounds are also identifiable
    # directly on the UNMUTED game ROM. The delayed case overlaps Pulse 1:
    # interpreting the mixed crossing frequency as a Pulse 2 pitch is wrong.
    if case.name in ('edges','death'):
        assert same and abs(fundamental(mixed_early,rate)-expected)<expected*.02
    elif case.name=='restart-late':
        assert not same and level(mixed_early)>100
    return dict(mixed_early_equals_solo=same,mixed_early_ms=[3,12],
                mixed_early_hz=round(fundamental(mixed_early,rate),3) if same else None,cpu_hz=CPU_HZ,sample_rate=rate,samples_per_channel=len(mix),
                integration_rom=case.name,control_rom=control.name,
                trigger_cpu=event['trigger'],trigger_sample=sample,publish_sample=publish,
                table_half_ticks=ticks,half_frame_ms=round(half_ms,3),
                interior_ms=[5,round(min(earliest-3,35),3)],interior_sample=[idx(5),idx(min(earliest-3,35))],
                expected_hz=round(expected,3),measured_hz=round(freq,3),isolated_rms=round(rms,3),
                pre_rms=round(pre,3),post_rms=round(silent,3),post_ms=[round(latest+9,3),round(post_ms,3)],
                onset_ms_bin=min(loud),last_loud_ms_bin=max(loud),
                mixed_interior_rms=round(level(window(mix,5,min(earliest-3,35))),3),
                mixed_post_rms=round(level(window(mix,latest+9,post_ms)),3),
                silent_before_publish=inside)
