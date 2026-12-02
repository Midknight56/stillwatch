export function createRing() {
  let audio;
  let bus;
  let timer;

  async function arm() {
    audio ??= new AudioContext();
    await audio.resume();
  }

  function pulse() {
    if (audio.state !== "running") return;
    const now = audio.currentTime;
    for (const [offset, frequency] of [[0, 740], [0.18, 980], [0.36, 740]]) {
      const oscillator = audio.createOscillator();
      const envelope = audio.createGain();
      const start = now + offset;
      oscillator.type = "triangle";
      oscillator.frequency.value = frequency;
      envelope.gain.setValueAtTime(0, start);
      envelope.gain.linearRampToValueAtTime(0.45, start + 0.025);
      envelope.gain.linearRampToValueAtTime(0, start + 0.14);
      oscillator.connect(envelope).connect(bus);
      oscillator.start(start);
      oscillator.stop(start + 0.15);
    }
  }

  function stop() {
    if (!bus) return;
    clearInterval(timer);
    bus.disconnect();
    bus = undefined;
  }

  function setActive(active) {
    if (!active) stop();
    else if (!bus && audio?.state === "running") {
      bus = audio.createGain();
      bus.connect(audio.destination);
      pulse();
      timer = setInterval(pulse, 1150);
    }
  }

  return { arm, setActive, get armed() { return audio?.state === "running"; } };
}
