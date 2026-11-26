#!/usr/bin/env python3
"""Compara sete classificadores sobre as mesmas caracteristicas MFCC do Edge Impulse,
com a acuracia medida depois da quantizacao para int8.

Documentacao: docs/comparar_modelos.md
"""

import argparse
import glob
import json
import os
import sys
import time
from pathlib import Path

import numpy as np

CLASSES_EI = ["Aumentar", "Confirmar", "Controle", "Desconhecido", "Desligar", "Diminuir",
              "Ligar", "Mudar", "Proximo", "Silencio", "Voltar", "_noise_"]
COEFS = 13                 # coeficientes MFCC por quadro


# ----------------------------------------------------------------- dados
def achar(pasta, padrao):
    achados = sorted(glob.glob(str(Path(pasta) / padrao)))
    if not achados:
        sys.exit(f"Nao achei {padrao} em {Path(pasta).resolve()}")
    return achados[-1]


def coluna_do_rotulo(y):
    """O Edge Impulse exporta y como (N, 4); uma das colunas e o rotulo (1 a N classes)."""
    if y.ndim == 1:
        return y
    for c in range(y.shape[1]):
        n = len(np.unique(y[:, c]))
        if 2 <= n <= 64:
            return y[:, c]
    sys.exit(f"Nao reconheci a coluna do rotulo em y com formato {y.shape}")


def carregar(pasta):
    Xtr = np.load(achar(pasta, "*X_training*.npy")).astype(np.float32)
    Xte = np.load(achar(pasta, "*X_testing*.npy")).astype(np.float32)
    ytr = coluna_do_rotulo(np.load(achar(pasta, "*y_training*.npy"))).astype(np.int64)
    yte = coluna_do_rotulo(np.load(achar(pasta, "*y_testing*.npy"))).astype(np.int64)
    base = min(ytr.min(), yte.min())          # o Edge Impulse numera a partir de 1
    ytr, yte = ytr - base, yte - base
    n = int(max(ytr.max(), yte.max()) + 1)
    nomes = CLASSES_EI if n == len(CLASSES_EI) else [f"classe_{i}" for i in range(n)]
    print(f"Treino {Xtr.shape}, teste {Xte.shape}, {n} classes")
    print("  amostras por classe (treino/teste):")
    for i, nome in enumerate(nomes):
        print(f"    {i:2d} {nome:<13} {int((ytr == i).sum()):5d} {int((yte == i).sum()):5d}")
    return Xtr, ytr, Xte, yte, nomes


# ----------------------------------------------------------------- metricas
def metricas(y, p, n):
    acc = float((y == p).mean())
    recall, f1 = [], []
    for c in range(n):
        tp = int(((y == c) & (p == c)).sum())
        fn = int(((y == c) & (p != c)).sum())
        fp = int(((y != c) & (p == c)).sum())
        r = tp / (tp + fn) if tp + fn else 0.0
        pr = tp / (tp + fp) if tp + fp else 0.0
        recall.append(r)
        f1.append(2 * pr * r / (pr + r) if pr + r else 0.0)
    return acc, float(np.mean(f1)), recall


# ----------------------------------------------------------------- KNN
def rodar_knn(Xtr, ytr, Xval, yval, Xte, yte, n):
    from sklearn.neighbors import KNeighborsClassifier
    from sklearn.preprocessing import StandardScaler
    esc = StandardScaler().fit(Xtr)
    melhor = None
    for k in (1, 3, 5, 7, 9, 15):
        knn = KNeighborsClassifier(n_neighbors=k, weights="distance").fit(esc.transform(Xtr), ytr)
        a = (knn.predict(esc.transform(Xval)) == yval).mean()
        print(f"    k={k:2d}: validacao {a:.4f}")
        if melhor is None or a > melhor[1]:
            melhor = (k, a)
    k = melhor[0]
    Xall = np.concatenate([Xtr, Xval])
    yall = np.concatenate([ytr, yval])
    esc = StandardScaler().fit(Xall)
    knn = KNeighborsClassifier(n_neighbors=k, weights="distance").fit(esc.transform(Xall), yall)
    t0 = time.time()
    p = knn.predict(esc.transform(Xte))
    acc, f1, rec = metricas(yte, p, n)
    n_ref, dim = Xall.shape
    return {
        "modelo": f"KNN (k={k})", "chave": "knn",
        "parametros": int(n_ref * dim), "kb_int8": round(n_ref * dim / 1024, 1),
        "macs": int(n_ref * dim), "acc_f32": [acc], "acc_int8": [acc], "f1_int8": [f1],
        "recall_int8": [rec], "ops": "distancia a todos os exemplos",
        "obs": f"guarda {n_ref} exemplos; teste levou {time.time() - t0:.1f} s no PC",
    }


# ----------------------------------------------------------------- redes
def construir(nome, entrada, n, keras):
    L = keras.layers
    x_in = keras.Input(shape=(entrada,))
    x = L.GaussianNoise(0.2)(x_in)                      # o mesmo ruido de entrada do Edge Impulse
    quadros = entrada // COEFS
    if nome == "dnn":
        for _ in range(3):
            x = L.Dense(128, activation="relu")(x)
            x = L.Dropout(0.25)(x)
    elif nome in ("cnn1d_8_16", "cnn1d_16_32"):
        f1, f2 = (8, 16) if nome == "cnn1d_8_16" else (16, 32)
        x = L.Reshape((quadros, COEFS))(x)
        for f in (f1, f2):
            x = L.Conv1D(f, 3, padding="same", activation="relu")(x)
            x = L.MaxPooling1D(2, padding="same")(x)
            x = L.Dropout(0.25)(x)
        x = L.Flatten()(x)
    elif nome in ("lstm", "gru"):
        x = L.Reshape((quadros, COEFS))(x)
        x = (L.LSTM if nome == "lstm" else L.GRU)(64, unroll=True)(x)
        x = L.Dropout(0.25)(x)
    elif nome == "dscnn":
        x = L.Reshape((quadros, COEFS, 1))(x)
        x = L.Conv2D(64, (10, 4), strides=(2, 2), padding="same", use_bias=False)(x)
        x = L.ReLU()(L.BatchNormalization()(x))
        for _ in range(4):
            x = L.DepthwiseConv2D((3, 3), padding="same", use_bias=False)(x)
            x = L.ReLU()(L.BatchNormalization()(x))
            x = L.Conv2D(64, (1, 1), use_bias=False)(x)
            x = L.ReLU()(L.BatchNormalization()(x))
        x = L.Dropout(0.25)(x)
        x = L.GlobalAveragePooling2D()(x)
    else:
        raise ValueError(nome)
    saida = L.Dense(n, activation="softmax")(x)
    return keras.Model(x_in, saida, name=nome)


def contar_macs(modelo, keras):
    """Multiplicacoes-acumulacoes por janela (aproximado, so as camadas que pesam)."""
    L = keras.layers
    total = 0
    for camada in modelo.layers:
        try:
            ent = tuple(camada.input.shape)[1:]
            sai = tuple(camada.output.shape)[1:]
        except Exception:
            continue
        if isinstance(camada, L.Dense):
            total += int(np.prod(ent)) * camada.units
        elif isinstance(camada, L.DepthwiseConv2D):
            kh, kw = camada.kernel_size
            total += sai[0] * sai[1] * kh * kw * ent[-1] * camada.depth_multiplier
        elif isinstance(camada, L.Conv2D):
            kh, kw = camada.kernel_size
            total += sai[0] * sai[1] * kh * kw * ent[-1] * camada.filters
        elif isinstance(camada, L.Conv1D):
            total += sai[0] * camada.kernel_size[0] * ent[-1] * camada.filters
        elif isinstance(camada, (L.LSTM, L.GRU)):
            portas = 4 if isinstance(camada, L.LSTM) else 3
            total += ent[0] * portas * camada.units * (ent[-1] + camada.units)
    return int(total)


def _conversor(modelo, entrada, tf, jeito):
    """Conversor TFLite direto do Keras ou com os pesos congelados como constantes."""
    if jeito == "congelado":
        from tensorflow.python.framework.convert_to_constants import (
            convert_variables_to_constants_v2)
        fn = tf.function(lambda x: modelo(x, training=False))
        concreta = fn.get_concrete_function(tf.TensorSpec([1, entrada], tf.float32))
        return tf.lite.TFLiteConverter.from_concrete_functions(
            [convert_variables_to_constants_v2(concreta)])
    return tf.lite.TFLiteConverter.from_keras_model(modelo)


def para_tflite_int8(modelo, Xrep, tf):
    """Tenta int8 completo (entrada e saida int8, como no microcontrolador); se falhar, misto."""
    entrada = Xrep.shape[1]

    def representativo():
        for i in range(min(300, len(Xrep))):
            yield [Xrep[i:i + 1]]

    erros = []
    for completo in (True, False):
        for jeito in ("keras", "congelado"):
            try:
                print(f"    convertendo ({jeito}, {'int8' if completo else 'misto'})...", flush=True)
                conv = _conversor(modelo, entrada, tf, jeito)
                conv.optimizations = [tf.lite.Optimize.DEFAULT]
                conv.representative_dataset = representativo
                if completo:
                    conv.target_spec.supported_ops = [tf.lite.OpsSet.TFLITE_BUILTINS_INT8]
                    conv.inference_input_type = tf.int8
                    conv.inference_output_type = tf.int8
                return conv.convert(), "int8 completo" if completo else "misto (parte em float)"
            except Exception as erro:
                msg = (f"{jeito}/{'int8' if completo else 'misto'}: "
                       f"{str(erro).strip().splitlines()[-1][:160] if str(erro).strip() else repr(erro)}")
                print(f"      falhou -> {msg}", flush=True)
                erros.append(msg)
    raise RuntimeError("Nenhuma conversao funcionou:\n  " + "\n  ".join(erros))


def avaliar_tflite(conteudo, X, tf):
    print(f"    avaliando o modelo TFLite ({len(conteudo) // 1024} KB) no teste...", flush=True)
    it = tf.lite.Interpreter(model_content=conteudo)
    it.allocate_tensors()
    ent, sai = it.get_input_details()[0], it.get_output_details()[0]
    try:
        ops = sorted({d["op_name"] for d in it._get_ops_details()})
    except Exception:
        ops = []
    preds = []
    for i in range(len(X)):
        x = X[i:i + 1]
        if ent["dtype"] == np.int8:
            s, z = ent["quantization"]
            x = np.clip(np.round(x / s + z), -128, 127).astype(np.int8)
        it.set_tensor(ent["index"], x)
        it.invoke()
        preds.append(int(np.argmax(it.get_tensor(sai["index"])[0])))
    return np.array(preds), ops


def rodar_rede(nome, Xtr, ytr, Xval, yval, Xte, yte, n, sementes, epocas):
    import tensorflow as tf
    keras = tf.keras
    from sklearn.utils.class_weight import compute_class_weight
    pesos = compute_class_weight("balanced", classes=np.arange(n), y=ytr)
    pesos = {i: float(p) for i, p in enumerate(pesos)}
    r = {"chave": nome, "acc_f32": [], "acc_int8": [], "f1_int8": [], "recall_int8": []}
    for s in range(sementes):
        keras.utils.set_random_seed(100 + s)
        m = construir(nome, Xtr.shape[1], n, keras)
        m.compile(optimizer=keras.optimizers.Adam(0.003, clipnorm=1.0),
                  loss="sparse_categorical_crossentropy", metrics=["accuracy"])
        t0 = time.time()
        print(f"    semente {s + 1}: treinando...", flush=True)
        m.fit(Xtr, ytr, validation_data=(Xval, yval), epochs=epocas, batch_size=32,
              class_weight=pesos, verbose=0,
              callbacks=[keras.callbacks.EarlyStopping(monitor="val_accuracy", patience=20,
                                                       restore_best_weights=True),
                         keras.callbacks.ReduceLROnPlateau(monitor="val_loss", factor=0.5,
                                                           patience=8, min_lr=1e-5)])
        p32 = np.argmax(m.predict(Xte, verbose=0), axis=1)
        acc32 = float((p32 == yte).mean())
        try:
            tfl, modo = para_tflite_int8(m, Xtr, tf)
            p8, ops = avaliar_tflite(tfl, Xte, tf)
        except Exception as erro:                     # uma falha nao derruba a comparacao
            print(f"    conversao int8 falhou: {erro}")
            tfl, modo, p8, ops = b"", "SEM int8 (conversao falhou; numeros em float32)", p32, []
        acc8, f18, rec8 = metricas(yte, p8, n)
        r["acc_f32"].append(acc32)
        r["acc_int8"].append(acc8)
        r["f1_int8"].append(f18)
        r["recall_int8"].append(rec8)
        r.update(parametros=int(m.count_params()), kb_int8=round(len(tfl) / 1024, 1),
                 macs=contar_macs(m, keras), ops=", ".join(ops), obs=modo, modelo=NOMES[nome])
        print(f"    semente {s + 1}/{sementes}: float32 {acc32:.4f} | int8 {acc8:.4f} "
              f"| {time.time() - t0:.0f} s | {modo}")
    return r


NOMES = {"knn": "KNN", "dnn": "DNN (MLP 3x128)", "cnn1d_8_16": "CNN 1D 8/16 (v2)",
         "cnn1d_16_32": "CNN 1D 16/32 (v3)", "lstm": "LSTM 64", "gru": "GRU 64",
         "dscnn": "DS-CNN 64 (v4)"}


# ----------------------------------------------------------------- relatorio
def media(v):
    return f"{100 * np.mean(v):.1f}" + (f" ± {100 * np.std(v):.1f}" if len(v) > 1 else "")


def escrever(resultados, nomes, saida, n_teste):
    saida.mkdir(exist_ok=True)
    linhas = ["# Comparação de modelos (mesmas características MFCC, teste do Edge Impulse)\n",
              f"Teste: {n_teste} janelas de 1 s. Acurácia em %, média ± desvio entre sementes.\n",
              "| Modelo | Parâmetros | Tamanho int8 (KB) | MACs por janela "
              "| Acurácia float32 | Acurácia int8 | F1 macro int8 | Mudar (recall int8) |",
              "|---|---|---|---|---|---|---|---|"]
    i_mudar = nomes.index("Mudar") if "Mudar" in nomes else None
    for r in resultados:
        mudar = (media([rc[i_mudar] for rc in r["recall_int8"]]) if i_mudar is not None else "—")
        linhas.append(f"| {r['modelo']} | {r['parametros']:,} | {r['kb_int8']} | {r['macs']:,} "
                      f"| {media(r['acc_f32'])} | {media(r['acc_int8'])} | {media(r['f1_int8'])} | {mudar} |")
    linhas += ["",
               "- O número de MACs não prevê o tempo no microcontrolador: meça na placa "
               "(linha TEMPO do firmware).",
               "- **KNN**: o “tamanho” é guardar todos os exemplos de treino (1 byte por valor) e os "
               "“MACs” são as comparações com todos eles a cada janela.", ""]
    linhas.append("## Operações TFLite e observações\n")
    for r in resultados:
        linhas.append(f"- **{r['modelo']}**: {r.get('obs', '')}. Ops: {r.get('ops', '')}")
    (saida / "tabela.md").write_text("\n".join(linhas) + "\n", encoding="utf-8")

    pc = ["# Acerto por classe (recall, int8, média entre sementes)\n",
          "| Classe | " + " | ".join(r["modelo"] for r in resultados) + " |",
          "|---|" + "---|" * len(resultados)]
    for c, nome in enumerate(nomes):
        pc.append(f"| {nome} | " + " | ".join(
            f"{100 * np.mean([rc[c] for rc in r['recall_int8']]):.1f}" for r in resultados) + " |")
    (saida / "por_classe.md").write_text("\n".join(pc) + "\n", encoding="utf-8")
    (saida / "resultados.json").write_text(json.dumps(resultados, indent=1, ensure_ascii=False),
                                           encoding="utf-8")
    print("\n" + "\n".join(linhas[:4 + len(resultados)]))
    print(f"\nArquivos em {saida.resolve()}")


def main():
    ap = argparse.ArgumentParser(description="Compara arquiteturas sobre as caracteristicas do Edge Impulse.")
    ap.add_argument("--features", default="features")
    ap.add_argument("--saida", default="resultados_comparacao")
    ap.add_argument("--modelos", nargs="+", default=list(NOMES), choices=list(NOMES))
    ap.add_argument("--sementes", type=int, default=3)
    ap.add_argument("--epocas", type=int, default=150)
    args = ap.parse_args()
    os.environ.setdefault("TF_CPP_MIN_LOG_LEVEL", "2")
    import importlib.util
    if importlib.util.find_spec("tf_keras"):
        os.environ["TF_USE_LEGACY_KERAS"] = "1"       # Keras 2, o mesmo do Edge Impulse
        print("Usando tf_keras (Keras 2)")
    else:
        print("AVISO: tf_keras nao instalado; a conversao int8 pode falhar. "
              "Instale com: pip install tf_keras")

    Xtr0, ytr0, Xte, yte, nomes = carregar(args.features)
    from sklearn.model_selection import train_test_split
    Xtr, Xval, ytr, yval = train_test_split(Xtr0, ytr0, test_size=0.2, stratify=ytr0,
                                            random_state=42)
    print(f"Validação separada do treino: {len(Xval)} janelas (20%, estratificada)\n")
    n = len(nomes)
    resultados = []
    for chave in args.modelos:
        print(f"== {NOMES[chave]}")
        if chave == "knn":
            resultados.append(rodar_knn(Xtr, ytr, Xval, yval, Xte, yte, n))
        else:
            resultados.append(rodar_rede(chave, Xtr, ytr, Xval, yval, Xte, yte, n,
                                         args.sementes, args.epocas))
        escrever(resultados, nomes, Path(args.saida), len(Xte))   # salva a cada modelo


if __name__ == "__main__":
    main()
