// Señales de una lectura por escaneo (solo presentación): tono agudo si salió bien; grave y vibración si no.

let audio: AudioContext | null = null;

/** Tono corto con WebAudio (sin archivos); en navegadores sin soporte no suena y nada falla. */
function tono(hz: number) {
  try {
    const Contexto = window.AudioContext ?? (window as { webkitAudioContext?: typeof AudioContext }).webkitAudioContext;
    if (!Contexto) return;
    audio ??= new Contexto();
    const oscilador = audio.createOscillator();
    const volumen = audio.createGain();
    oscilador.frequency.value = hz;
    volumen.gain.value = 0.1;
    oscilador.connect(volumen).connect(audio.destination);
    oscilador.start();
    oscilador.stop(audio.currentTime + 0.12);
  } catch {
    // sin audio no se pierde nada: el resultado también se ve y se anuncia
  }
}

export function senalLectura(bien: boolean) {
  if (bien) {
    tono(880);
    return;
  }
  tono(220);
  if (typeof navigator.vibrate === "function") navigator.vibrate(200);
}
