// ResNet18 de dos cabezas, la misma que entrena scripts/red_mccallum/entrenar.py.
// Entrada: recorte RGB de 224 px. Salida: 2 logits (hay pérdida visible, o no)
// y 16 logits de causa, en el orden de comun.py.
//
// El visor no ejecuta este archivo. La ficha lee propuestas.json, armado con
// los pesos Python. Aquí no hay pesos entrenados: el paso hacia adelante
// existe para que la arquitectura se pueda leer y compilar.

#include <cmath>
#include <iostream>
#include <vector>

struct Tensor {
    int n = 1, c = 0, h = 0, w = 0;
    std::vector<float> v;

    float& en(int ni, int ci, int y, int x) {
        return v[((ni * c + ci) * h + y) * w + x];
    }
    float en(int ni, int ci, int y, int x) const {
        return v[((ni * c + ci) * h + y) * w + x];
    }
};

static Tensor tensor(int n, int c, int h, int w, float valor = 0.f) {
    return Tensor{n, c, h, w, std::vector<float>(static_cast<size_t>(n) * c * h * w, valor)};
}

struct Conv {
    int entra = 0, sale = 0, k = 0, paso = 1, relleno = 0;
    std::vector<float> peso;

    Conv() = default;
    Conv(int entra_, int sale_, int k_, int paso_, int relleno_)
        : entra(entra_), sale(sale_), k(k_), paso(paso_), relleno(relleno_),
          peso(static_cast<size_t>(sale_) * entra_ * k_ * k_, 0.f) {}

    long long parametros() const { return static_cast<long long>(peso.size()); }

    Tensor adelante(const Tensor& x) const {
        const int ah = (x.h + 2 * relleno - k) / paso + 1;
        const int aw = (x.w + 2 * relleno - k) / paso + 1;
        Tensor y = tensor(x.n, sale, ah, aw);
        for (int ni = 0; ni < x.n; ++ni) {
            for (int oc = 0; oc < sale; ++oc) {
                for (int oy = 0; oy < ah; ++oy) {
                    for (int ox = 0; ox < aw; ++ox) {
                        float s = 0.f;
                        for (int ic = 0; ic < entra; ++ic) {
                            for (int ky = 0; ky < k; ++ky) {
                                const int iy = oy * paso + ky - relleno;
                                if (iy < 0 || iy >= x.h) continue;
                                for (int kx = 0; kx < k; ++kx) {
                                    const int ix = ox * paso + kx - relleno;
                                    if (ix < 0 || ix >= x.w) continue;
                                    const size_t ip =
                                        (((static_cast<size_t>(oc) * entra + ic) * k + ky) * k) + kx;
                                    s += x.en(ni, ic, iy, ix) * peso[ip];
                                }
                            }
                        }
                        y.en(ni, oc, oy, ox) = s;
                    }
                }
            }
        }
        return y;
    }
};

struct Norma {
    int canales = 0;
    std::vector<float> gamma, beta, media, varianza;

    Norma() = default;
    explicit Norma(int canales_)
        : canales(canales_), gamma(canales_, 1.f), beta(canales_, 0.f),
          media(canales_, 0.f), varianza(canales_, 1.f) {}

    long long parametros() const {
        return static_cast<long long>(gamma.size() + beta.size());
    }

    Tensor adelante(const Tensor& x) const {
        Tensor y = x;
        constexpr float eps = 1e-5f;
        for (int ni = 0; ni < x.n; ++ni) {
            for (int c = 0; c < x.c; ++c) {
                const float escala = gamma[c] / std::sqrt(varianza[c] + eps);
                for (int yy = 0; yy < x.h; ++yy) {
                    for (int xx = 0; xx < x.w; ++xx) {
                        y.en(ni, c, yy, xx) = escala * (x.en(ni, c, yy, xx) - media[c]) + beta[c];
                    }
                }
            }
        }
        return y;
    }
};

static Tensor relu(Tensor x) {
    for (float& valor : x.v) {
        if (valor < 0.f) valor = 0.f;
    }
    return x;
}

static Tensor sumar(const Tensor& a, const Tensor& b) {
    Tensor y = a;
    for (size_t i = 0; i < y.v.size(); ++i) y.v[i] += b.v[i];
    return y;
}

static Tensor maxpool(const Tensor& x) {
    constexpr int k = 3, paso = 2, relleno = 1;
    const int ah = (x.h + 2 * relleno - k) / paso + 1;
    const int aw = (x.w + 2 * relleno - k) / paso + 1;
    Tensor y = tensor(x.n, x.c, ah, aw);
    for (int ni = 0; ni < x.n; ++ni) {
        for (int c = 0; c < x.c; ++c) {
            for (int oy = 0; oy < ah; ++oy) {
                for (int ox = 0; ox < aw; ++ox) {
                    float m = -1e30f;
                    for (int ky = 0; ky < k; ++ky) {
                        const int iy = oy * paso + ky - relleno;
                        if (iy < 0 || iy >= x.h) continue;
                        for (int kx = 0; kx < k; ++kx) {
                            const int ix = ox * paso + kx - relleno;
                            if (ix < 0 || ix >= x.w) continue;
                            m = std::max(m, x.en(ni, c, iy, ix));
                        }
                    }
                    y.en(ni, c, oy, ox) = m;
                }
            }
        }
    }
    return y;
}

static Tensor promedio(const Tensor& x) {
    Tensor y = tensor(x.n, x.c, 1, 1);
    const float n = static_cast<float>(x.h * x.w);
    for (int ni = 0; ni < x.n; ++ni) {
        for (int c = 0; c < x.c; ++c) {
            float s = 0.f;
            for (int yy = 0; yy < x.h; ++yy)
                for (int xx = 0; xx < x.w; ++xx) s += x.en(ni, c, yy, xx);
            y.en(ni, c, 0, 0) = s / n;
        }
    }
    return y;
}

struct Lineal {
    int entra = 0, sale = 0;
    std::vector<float> peso;
    std::vector<float> sesgo;

    Lineal() = default;
    Lineal(int entra_, int sale_)
        : entra(entra_), sale(sale_),
          peso(static_cast<size_t>(sale_) * entra_, 0.f),
          sesgo(static_cast<size_t>(sale_), 0.f) {}

    long long parametros() const { return static_cast<long long>(peso.size() + sesgo.size()); }

    Tensor adelante(const Tensor& x) const {
        Tensor y = tensor(x.n, sale, 1, 1);
        for (int ni = 0; ni < x.n; ++ni) {
            for (int oc = 0; oc < sale; ++oc) {
                float s = sesgo[static_cast<size_t>(oc)];
                for (int ic = 0; ic < entra; ++ic) {
                    s += x.en(ni, ic, 0, 0) * peso[static_cast<size_t>(oc) * entra + ic];
                }
                y.en(ni, oc, 0, 0) = s;
            }
        }
        return y;
    }
};

struct Bloque {
    Conv conv1, conv2, atajo;
    Norma norma1, norma2, norma_atajo;
    bool proyecta = false;

    Bloque(int entra, int sale, int paso)
        : conv1(entra, sale, 3, paso, 1), conv2(sale, sale, 3, 1, 1),
          norma1(sale), norma2(sale), proyecta(paso != 1 || entra != sale) {
        if (proyecta) {
            atajo = Conv(entra, sale, 1, paso, 0);
            norma_atajo = Norma(sale);
        }
    }

    long long parametros() const {
        long long n = conv1.parametros() + conv2.parametros() + norma1.parametros() + norma2.parametros();
        if (proyecta) n += atajo.parametros() + norma_atajo.parametros();
        return n;
    }

    Tensor adelante(const Tensor& x) const {
        Tensor y = relu(norma1.adelante(conv1.adelante(x)));
        y = norma2.adelante(conv2.adelante(y));
        const Tensor s = proyecta ? norma_atajo.adelante(atajo.adelante(x)) : x;
        return relu(sumar(y, s));
    }
};

struct Etapa {
    std::vector<Bloque> bloques;
    explicit Etapa(std::vector<Bloque> bloques_) : bloques(std::move(bloques_)) {}

    long long parametros() const {
        long long n = 0;
        for (const Bloque& b : bloques) n += b.parametros();
        return n;
    }

    Tensor adelante(Tensor x) const {
        for (const Bloque& b : bloques) x = b.adelante(x);
        return x;
    }
};

static Etapa etapa(int entra, int sale, int cantidad, int paso) {
    std::vector<Bloque> bloques;
    bloques.emplace_back(entra, sale, paso);
    for (int i = 1; i < cantidad; ++i) bloques.emplace_back(sale, sale, 1);
    return Etapa(std::move(bloques));
}

struct Red {
    Conv tallo{3, 64, 7, 2, 3};
    Norma norma_tallo{64};
    Etapa e1 = etapa(64, 64, 2, 1);
    Etapa e2 = etapa(64, 128, 2, 2);
    Etapa e3 = etapa(128, 256, 2, 2);
    Etapa e4 = etapa(256, 512, 2, 2);
    Lineal binaria{512, 2};
    Lineal causa{512, 16};

    long long parametros() const {
        return tallo.parametros() + norma_tallo.parametros() + e1.parametros() + e2.parametros()
            + e3.parametros() + e4.parametros() + binaria.parametros() + causa.parametros();
    }

    void adelante(const Tensor& imagen, Tensor& logits_bin, Tensor& logits_causa) const {
        Tensor h = relu(norma_tallo.adelante(tallo.adelante(imagen)));
        h = maxpool(h);
        h = e4.adelante(e3.adelante(e2.adelante(e1.adelante(h))));
        h = promedio(h);
        logits_bin = binaria.adelante(h);
        logits_causa = causa.adelante(h);
    }
};

int main() {
    const Red red;
    const Tensor imagen = tensor(1, 3, 224, 224);
    Tensor binaria, causa;
    red.adelante(imagen, binaria, causa);
    std::cout << "ResNet18 de dos cabezas\n"
              << "entrada " << imagen.n << "x" << imagen.c << "x" << imagen.h << "x" << imagen.w << "\n"
              << "vector 512\n"
              << "cabeza binaria " << binaria.c << "\n"
              << "cabeza de causa " << causa.c << "\n"
              << "parametros " << red.parametros() << "\n";
    return binaria.c == 2 && causa.c == 16 ? 0 : 1;
}
