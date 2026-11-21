"""Control del USRP N210 (UBX-40) con la API de Python de UHD (sin GNU Radio)."""
import time

import numpy as np
import uhd


def _esperar_lo(u, sensor_fn, nombres_fn, timeout=2.0):
    if "lo_locked" not in nombres_fn(0):
        return True
    t0 = time.time()
    while time.time() - t0 < timeout:
        if sensor_fn("lo_locked", 0).to_bool():
            return True
        time.sleep(0.01)
    return False


def abrir_rx(cfg):
    c = cfg["rx"]
    u = uhd.usrp.MultiUSRP(c["direccion"])
    u.set_rx_rate(cfg["tasa_muestreo"], 0)
    u.set_rx_freq(uhd.types.TuneRequest(cfg["frecuencia_hz"]), 0)
    u.set_rx_gain(float(c["ganancia_db"]), 0)
    u.set_rx_antenna(c["antena"], 0)
    try:                                   # la UBX no tiene AGC; por si acaso
        u.set_rx_agc(False, 0)
    except Exception:
        pass
    if not _esperar_lo(u, u.get_rx_sensor, u.get_rx_sensor_names):
        raise RuntimeError("El LO de RX no enganchó")
    st = u.get_rx_stream(uhd.usrp.StreamArgs("fc32", "sc16"))
    return u, st


def abrir_tx(cfg, u=None):
    c = cfg["tx"]
    u = u or uhd.usrp.MultiUSRP(c["direccion"])
    u.set_tx_rate(cfg["tasa_muestreo"], 0)
    u.set_tx_freq(uhd.types.TuneRequest(cfg["frecuencia_hz"]), 0)
    u.set_tx_gain(float(c["ganancia_db"]), 0)
    u.set_tx_antenna(c["antena"], 0)
    if not _esperar_lo(u, u.get_tx_sensor, u.get_tx_sensor_names):
        raise RuntimeError("El LO de TX no enganchó")
    st = u.get_tx_stream(uhd.usrp.StreamArgs("fc32", "sc16"))
    return u, st


def estado(u, lado="rx"):
    g = u.get_rx_gain if lado == "rx" else u.get_tx_gain
    f = u.get_rx_freq if lado == "rx" else u.get_tx_freq
    tasa = u.get_rx_rate if lado == "rx" else u.get_tx_rate
    ant = u.get_rx_antenna if lado == "rx" else u.get_tx_antenna
    return dict(frecuencia_real_hz=f(0), tasa_real=tasa(0), ganancia_real_db=g(0), antena=ant(0))


def capturar(st, n, descartar=0):
    """Captura n muestras (tras descartar las primeras). Devuelve (iq, n_overflows)."""
    total = int(n + descartar)
    buf = np.empty(total, np.complex64)
    rx = np.zeros((1, st.get_max_num_samps()), np.complex64)
    md = uhd.types.RXMetadata()
    cmd = uhd.types.StreamCMD(uhd.types.StreamMode.num_done)
    cmd.num_samps = total
    cmd.stream_now = True
    st.issue_stream_cmd(cmd)
    got, overflows = 0, 0
    while got < total:
        k = st.recv(rx, md, 1.0)
        if md.error_code == uhd.types.RXMetadataErrorCode.timeout:
            break
        if md.error_code == uhd.types.RXMetadataErrorCode.overflow:
            overflows += 1
            continue
        if md.error_code != uhd.types.RXMetadataErrorCode.none:
            raise RuntimeError(f"Error de recepción: {md.strerror()}")
        k = min(k, total - got)
        buf[got:got + k] = rx[0, :k]
        got += k
    return buf[descartar:got], overflows


def transmitir_en_bucle(st, periodo, detener, repeticiones_buffer=50):
    """Envía el periodo de forma continua hasta que detener() sea True."""
    buf = np.tile(np.asarray(periodo, np.complex64), repeticiones_buffer).reshape(1, -1)
    md = uhd.types.TXMetadata()
    md.start_of_burst = True
    md.end_of_burst = False
    md.has_time_spec = False
    enviados = 0
    while not detener():
        k = 0
        while k < buf.shape[1] and not detener():
            k += st.send(buf[:, k:], md, 1.0)
            md.start_of_burst = False
        enviados += k
    md.end_of_burst = True
    st.send(np.zeros((1, 1), np.complex64), md, 1.0)
    return enviados
