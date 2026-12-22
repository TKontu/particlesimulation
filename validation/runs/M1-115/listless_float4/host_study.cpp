// Host rounding and cell-occupancy study for M1-115 Tier-1 Step 2:
// cell-sorted dyadic-cell float4 working arrays + 27-cell listless traversal.
// LLM-built (R26/A84), not expert-reviewed. Host CPU only; zero GPU usage.
//
// Compares the Step 2 float4 representation:
//   pos_drho_s = (x_rel_cell, y_rel_cell, z_rel_cell, rho - rho0)
//   vel_vol_s  = (vx, vy, vz, m / rho)
//   dx = (pos_j.x - pos_i.x) + dcx * cell_f32
// against the current kernels/wcsph.cu f32-pair-with-f64-diff math:
//   ps_wcsph_rates_f32, ps_wcsph_density_rate_f32, ps_particle_shift_map_f32
// across all fluid-fluid pairs.

#include <algorithm>
#include <cmath>
#include <cstdint>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <vector>

namespace {

struct Float4 {
    float x, y, z, w;
};

struct StudyParams {
    double h;
    double alpha;
    double dp;
    double mass;
    double rho0;
    double c0;
    double mu;
    double gx, gy, gz;
    double delta;
    double pfloor;
    double dt;
    double shift_coef;
    double w_dp;
    double surf_lo;
    double surf_hi;
    double max_shift;
    double ox, oy, oz;
    double cell;
    int32_t nx, ny, nz;
    int32_t limiter;
    int32_t visc_form;
    int32_t pfloor_on;
};

struct StudyMetrics {
    // Neighbour parity (step-start)
    uint64_t total_pairs_ref;
    uint64_t total_pairs_f4;
    uint64_t missed_pairs;        // r_f64 < 2h && r_f64 > 1e-12*h, but not in f4
    uint64_t extra_pairs;         // in f4, but not in ref
    double max_dr_over_dp;        // max |r_f32 - r_f64| / dp over all ref pairs

    // Post-drift neighbour parity (step-start cells for f4 vs true post-drift cells for ref)
    uint64_t drift_total_pairs_ref;
    uint64_t drift_missed_pairs;
    uint64_t drift_extra_pairs;
    double drift_max_dr_over_dp;
    double max_drift_over_cell;

    // Acceleration (ps_wcsph_rates_f32)
    double a_abs_median;
    double a_abs_p99;
    double a_abs_max;
    double a_rel_median;
    double a_rel_p99;
    double a_rel_max;
    double a_scale_rms;

    // Density rate at step start (ps_wcsph_rates_f32)
    double drho_abs_median;
    double drho_abs_p99;
    double drho_abs_max;
    double drho_rel_median;
    double drho_rel_p99;
    double drho_rel_max;
    double drho_scale_rms;

    // Post-kick density rate (ps_wcsph_density_rate_f32)
    double drho_kick_abs_median;
    double drho_kick_abs_p99;
    double drho_kick_abs_max;
    double drho_kick_rel_median;
    double drho_kick_rel_p99;
    double drho_kick_rel_max;
    double drho_kick_scale_rms;

    // Post-drift particle shift (ps_particle_shift_map_f32, fluid-fluid part)
    double shift_abs_dp_median;
    double shift_abs_dp_p99;
    double shift_abs_dp_max;
    double shift_abs_dp_max_no_flip;
    double shift_rel_median;      // among particles with |s_ref| > 1e-6 * dp
    double shift_rel_p99;
    double shift_rel_max;
    double shift_max_ref_dp;
    uint64_t shift_active_count;  // |s_ref| > 1e-6 * dp
    uint64_t shift_class_flips;
    double shift_gamma_abs_max;

    // Interior lattice cancellation (if interior_mask provided)
    uint64_t interior_count;
    double interior_a_diff_max;      // max |a_f4 - a_ref| on interior
    double interior_a_f4_max;        // max |a_f4| on interior (for uniform rest lattice)
    double interior_a_ref_max;       // max |a_ref| on interior
    double interior_drho_diff_max;
    double interior_p_err_dp_pa;     // rho0 * dp * interior_a_diff_max
    double interior_p_err_col_pa;    // rho0 * (0.10 m) * interior_a_diff_max
};

inline float wendland_w_f32(float r, float h, float alpha) {
    float q = r / h;
    if (q >= 2.0f) return 0.0f;
    float t = 1.0f - 0.5f * q;
    return alpha * t * t * t * t * (2.0f * q + 1.0f);
}

inline float wendland_dw_f32(float r, float h, float alpha) {
    float q = r / h;
    if (q >= 2.0f) return 0.0f;
    float t = 1.0f - 0.5f * q;
    return alpha / h * (-5.0f * q) * t * t * t;
}

inline int32_t cell_axis(double v, double o, double cell, int32_t n) {
    double c = std::floor((v - o) / cell);
    if (!(c > 0.0)) return 0;
    if (c >= static_cast<double>(n - 1)) return n - 1;
    return static_cast<int32_t>(c);
}

inline double quantile_sorted(const std::vector<double> &v, double q) {
    if (v.empty()) return 0.0;
    if (v.size() == 1) return v[0];
    double idx = q * static_cast<double>(v.size() - 1);
    size_t lo = static_cast<size_t>(std::floor(idx));
    size_t hi = std::min(lo + 1, v.size() - 1);
    double frac = idx - static_cast<double>(lo);
    return v[lo] * (1.0 - frac) + v[hi] * frac;
}

struct Grid {
    int32_t nx, ny, nz;
    double ox, oy, oz, cell;
    std::vector<int32_t> cx, cy, cz;
    std::vector<uint32_t> order;       // sorted slot -> original particle index
    std::vector<uint32_t> cell_start;
    std::vector<uint32_t> cell_end;

    void build(const double *x, const double *y, const double *z, uint32_t n,
               double ox_, double oy_, double oz_, double cell_,
               int32_t nx_, int32_t ny_, int32_t nz_) {
        nx = nx_; ny = ny_; nz = nz_;
        ox = ox_; oy = oy_; oz = oz_; cell = cell_;
        cx.resize(n); cy.resize(n); cz.resize(n);
        size_t ncells = static_cast<size_t>(nx) * ny * nz;
        std::vector<uint32_t> count(ncells, 0);
        std::vector<uint32_t> key(n);
        for (uint32_t i = 0; i < n; ++i) {
            int32_t ix = cell_axis(x[i], ox, cell, nx);
            int32_t iy = cell_axis(y[i], oy, cell, ny);
            int32_t iz = cell_axis(z[i], oz, cell, nz);
            cx[i] = ix; cy[i] = iy; cz[i] = iz;
            uint32_t k = static_cast<uint32_t>(ix) +
                         static_cast<uint32_t>(nx) * (static_cast<uint32_t>(iy) +
                         static_cast<uint32_t>(ny) * static_cast<uint32_t>(iz));
            key[i] = k;
            count[k]++;
        }
        cell_start.resize(ncells);
        cell_end.resize(ncells);
        uint32_t sum = 0;
        for (size_t c = 0; c < ncells; ++c) {
            cell_start[c] = sum;
            sum += count[c];
            cell_end[c] = sum;
        }
        std::vector<uint32_t> cursor = cell_start;
        order.resize(n);
        for (uint32_t i = 0; i < n; ++i) {
            order[cursor[key[i]]++] = i;
        }
    }
};

inline int shift_class(double gam, double surf_lo, double surf_hi) {
    if (gam < surf_lo) return 0;
    if (gam < surf_hi) return 1;
    return 2;
}

inline void finalize_shift(double gam, double ggx, double ggy, double ggz,
                           double gcx, double gcy, double gcz,
                           double vxi, double vyi, double vzi,
                           const StudyParams &p,
                           double &sx, double &sy, double &sz) {
    sx = sy = sz = 0.0;
    if (gam < p.surf_lo) return;
    double u = std::sqrt(vxi * vxi + vyi * vyi + vzi * vzi);
    double D = p.shift_coef * p.h * u * p.dt;
    double ex = -D * gcx, ey = -D * gcy, ez = -D * gcz;
    if (gam < p.surf_hi) {
        double gn = std::sqrt(ggx * ggx + ggy * ggy + ggz * ggz);
        if (gn > 0.0) {
            double nx = -ggx / gn, ny = -ggy / gn, nz = -ggz / gn;
            double d = ex * nx + ey * ny + ez * nz;
            ex -= d * nx; ey -= d * ny; ez -= d * nz;
        } else {
            return;
        }
    }
    double m = std::sqrt(ex * ex + ey * ey + ez * ez);
    if (m > p.max_shift) {
        double f = p.max_shift / m;
        ex *= f; ey *= f; ez *= f;
    }
    sx = ex; sy = ey; sz = ez;
}

}  // namespace

extern "C" {

// Compute cell-occupancy histogram for all non-empty cells in a grid.
// Writes counts of non-empty cells into out_counts (caller allocates >= n).
// Returns number of non-empty cells.
uint32_t ps_cell_occupancy(const double *x, const double *y, const double *z, uint32_t n,
                           double ox, double oy, double oz, double cell,
                           int32_t nx, int32_t ny, int32_t nz,
                           uint32_t *out_counts) {
    size_t ncells = static_cast<size_t>(nx) * ny * nz;
    std::vector<uint32_t> count(ncells, 0);
    for (uint32_t i = 0; i < n; ++i) {
        int32_t ix = cell_axis(x[i], ox, cell, nx);
        int32_t iy = cell_axis(y[i], oy, cell, ny);
        int32_t iz = cell_axis(z[i], oz, cell, nz);
        size_t k = static_cast<size_t>(ix) +
                   static_cast<size_t>(nx) * (static_cast<size_t>(iy) +
                   static_cast<size_t>(ny) * static_cast<size_t>(iz));
        count[k]++;
    }
    uint32_t nonempty = 0;
    for (size_t c = 0; c < ncells; ++c) {
        if (count[c] > 0) out_counts[nonempty++] = count[c];
    }
    return nonempty;
}

// Run full Step 2 float4 vs f64-diff/f32-pair rounding study on all n particles.
// interior_mask: optional array of length n (1 = interior particle, 0 = boundary), may be nullptr.
// col_height_m: column height for equivalent pressure error (e.g. 0.10 m for tank_h40).
int ps_run_study(const double *x, const double *y, const double *z,
                 const double *vx, const double *vy, const double *vz,
                 const double *rho, uint32_t n,
                 const uint8_t *interior_mask, double col_height_m,
                 const StudyParams *params, StudyMetrics *out) {
    const StudyParams &p = *params;
    std::memset(out, 0, sizeof(*out));

    // Build step-start grid with dyadic cell size.
    Grid g0;
    g0.build(x, y, z, n, p.ox, p.oy, p.oz, p.cell, p.nx, p.ny, p.nz);

    // Pack cell-sorted float4 arrays at step start.
    const float cell_f32 = static_cast<float>(p.cell);
    std::vector<Float4> pos_drho_s(n);
    std::vector<Float4> vel_vol_s(n);
    std::vector<double> x_s(n), y_s(n), z_s(n), vx_s(n), vy_s(n), vz_s(n), rho_s(n);
    std::vector<int32_t> cx_s(n), cy_s(n), cz_s(n);
    std::vector<uint8_t> int_s(n, 0);

    for (uint32_t s = 0; s < n; ++s) {
        uint32_t orig = g0.order[s];
        x_s[s] = x[orig]; y_s[s] = y[orig]; z_s[s] = z[orig];
        vx_s[s] = vx[orig]; vy_s[s] = vy[orig]; vz_s[s] = vz[orig];
        rho_s[s] = rho[orig];
        int32_t cxi = g0.cx[orig], cyi = g0.cy[orig], czi = g0.cz[orig];
        cx_s[s] = cxi; cy_s[s] = cyi; cz_s[s] = czi;
        if (interior_mask) int_s[s] = interior_mask[orig];

        double rx = x_s[s] - (p.ox + static_cast<double>(cxi) * p.cell);
        double ry = y_s[s] - (p.oy + static_cast<double>(cyi) * p.cell);
        double rz = z_s[s] - (p.oz + static_cast<double>(czi) * p.cell);
        pos_drho_s[s] = {
            static_cast<float>(rx),
            static_cast<float>(ry),
            static_cast<float>(rz),
            static_cast<float>(rho_s[s] - p.rho0)
        };
        vel_vol_s[s] = {
            static_cast<float>(vx_s[s]),
            static_cast<float>(vy_s[s]),
            static_cast<float>(vz_s[s]),
            static_cast<float>(p.mass / rho_s[s])
        };
    }

    const float h = static_cast<float>(p.h);
    const float alpha = static_cast<float>(p.alpha);
    const float mass = static_cast<float>(p.mass);
    const float c0 = static_cast<float>(p.c0);
    const float c02 = c0 * c0;
    const float mu = static_cast<float>(p.mu);
    const float gx = static_cast<float>(p.gx);
    const float gy = static_cast<float>(p.gy);
    const float gz = static_cast<float>(p.gz);
    const float rho0_f = static_cast<float>(p.rho0);
    const float pf = static_cast<float>(p.pfloor);
    const float delta_f = static_cast<float>(p.delta);
    const float w_dp_f = static_cast<float>(p.w_dp);
    const float r_min_f = 1e-12f * h;
    const float r_max_f = 2.0f * h;
    const double r_min_d = 1e-12 * p.h;
    const double r_max_d = 2.0 * p.h;

    // Step 1: ps_wcsph_rates_f32 (acceleration + step-start density rate) and neighbour parity.
    std::vector<double> ax_ref(n), ay_ref(n), az_ref(n), drho_ref(n);
    std::vector<double> ax_f4(n), ay_f4(n), az_f4(n), drho_f4(n);

    uint64_t total_pairs_ref = 0, total_pairs_f4 = 0, missed_pairs = 0, extra_pairs = 0;
    double max_dr_over_dp = 0.0;

    for (uint32_t i = 0; i < n; ++i) {
        double xi = x_s[i], yi = y_s[i], zi = z_s[i];
        float ui_r = static_cast<float>(vx_s[i]), vi_r = static_cast<float>(vy_s[i]), wi_r = static_cast<float>(vz_s[i]);
        float ri_r = static_cast<float>(rho_s[i]);
        float pi_r = c02 * static_cast<float>(rho_s[i] - p.rho0);

        Float4 posi = pos_drho_s[i];
        Float4 veli = vel_vol_s[i];
        float ri_f4 = rho0_f + posi.w;
        float pi_f4 = c02 * posi.w;

        float fx_r = 0.0f, fy_r = 0.0f, fz_r = 0.0f, dr_r = 0.0f;
        float fx_4 = 0.0f, fy_4 = 0.0f, fz_4 = 0.0f, dr_4 = 0.0f;

        int32_t cxi = cx_s[i], cyi = cy_s[i], czi = cz_s[i];

        for (int32_t dcz = -1; dcz <= 1; ++dcz) {
            int32_t kz = czi + dcz;
            if (kz < 0 || kz >= p.nz) continue;
            float off_z = static_cast<float>(dcz) * cell_f32;
            for (int32_t dcy = -1; dcy <= 1; ++dcy) {
                int32_t ky = cyi + dcy;
                if (ky < 0 || ky >= p.ny) continue;
                float off_y = static_cast<float>(dcy) * cell_f32;
                for (int32_t dcx = -1; dcx <= 1; ++dcx) {
                    int32_t kx = cxi + dcx;
                    if (kx < 0 || kx >= p.nx) continue;
                    float off_x = static_cast<float>(dcx) * cell_f32;
                    size_t key = static_cast<size_t>(kx) +
                                 static_cast<size_t>(p.nx) * (static_cast<size_t>(ky) +
                                 static_cast<size_t>(p.ny) * static_cast<size_t>(kz));
                    uint32_t s0 = g0.cell_start[key];
                    uint32_t s1 = g0.cell_end[key];
                    for (uint32_t j = s0; j < s1; ++j) {
                        if (j == i) continue;

                        // Reference f64-diff
                        double dxd = x_s[j] - xi;
                        double dyd = y_s[j] - yi;
                        double dzd = z_s[j] - zi;
                        double r_d = std::sqrt(dxd * dxd + dyd * dyd + dzd * dzd);
                        bool in_ref_exact = (r_d > r_min_d && r_d < r_max_d);

                        float dx_r = static_cast<float>(dxd);
                        float dy_r = static_cast<float>(dyd);
                        float dz_r = static_cast<float>(dzd);
                        float r_r = std::sqrt(dx_r * dx_r + dy_r * dy_r + dz_r * dz_r);

                        // Float4 cell-relative diff
                        Float4 posj = pos_drho_s[j];
                        float dx_4 = (posj.x - posi.x) + off_x;
                        float dy_4 = (posj.y - posi.y) + off_y;
                        float dz_4 = (posj.z - posi.z) + off_z;
                        float r_4 = std::sqrt(dx_4 * dx_4 + dy_4 * dy_4 + dz_4 * dz_4);
                        bool in_f4 = (r_4 > r_min_f && r_4 < r_max_f);

                        if (in_ref_exact) {
                            total_pairs_ref++;
                            double err = std::abs(static_cast<double>(r_4) - r_d) / p.dp;
                            if (err > max_dr_over_dp) max_dr_over_dp = err;
                            if (!in_f4) missed_pairs++;
                        }
                        if (in_f4) {
                            total_pairs_f4++;
                            if (!in_ref_exact) extra_pairs++;
                        }

                        // Reference pair contribution (matches wcsph_rates_impl<float>)
                        if (r_r > r_min_f) {
                            float dw = wendland_dw_f32(r_r, h, alpha);
                            if (dw != 0.0f) {
                                float ex = dx_r / r_r, ey = dy_r / r_r, ez = dz_r / r_r;
                                float uL = ui_r * ex + vi_r * ey + wi_r * ez;
                                float rj = static_cast<float>(rho_s[j]);
                                float pj = c02 * static_cast<float>(rho_s[j] - p.rho0);
                                float uj = static_cast<float>(vx_s[j]);
                                float vj = static_cast<float>(vy_s[j]);
                                float wj = static_cast<float>(vz_s[j]);
                                float uR = uj * ex + vj * ey + wj * ez;
                                float Vj = mass / rj;
                                float gdx = gx * dx_r + gy * dy_r + gz * dz_r;
                                float rbar = 0.5f * (ri_r + rj);
                                float du = uL - uR;
                                float beta = p.limiter ? std::fmin(3.0f * std::fmax(du, 0.0f) / c0, 1.0f) : 1.0f;
                                float pim = pi_r, pjm = pj;
                                if (p.pfloor_on) {
                                    if (pim < pf) pim = pf;
                                    if (pjm < pf) pjm = pf;
                                }
                                float pstar = (rj * pim + ri_r * pjm) / (ri_r + rj) + 0.5f * beta * rbar * c0 * du;
                                float fp = 2.0f * pstar * Vj * dw / ri_r;
                                float fv = 2.0f * mu * Vj * dw / (r_r * ri_r);
                                float pax, pay, paz;
                                if (p.visc_form == 1) {
                                    float cc = 5.0f * fv * ((ui_r - uj) * ex + (vi_r - vj) * ey + (wi_r - wj) * ez);
                                    pax = (fp + cc) * ex; pay = (fp + cc) * ey; paz = (fp + cc) * ez;
                                } else {
                                    pax = fp * ex + fv * (ui_r - uj);
                                    pay = fp * ey + fv * (vi_r - vj);
                                    paz = fp * ez + fv * (wi_r - wj);
                                }
                                fx_r += pax; fy_r += pay; fz_r += paz;
                                float dP = (pi_r - pj) + rbar * gdx;
                                float ustar = 0.5f * (uL + uR) + 0.5f * dP / (rbar * c0);
                                dr_r += 2.0f * ri_r * Vj * (uL - ustar) * (-dw);
                                if (p.delta > 0.0) {
                                    float psi = (rj - ri_r) - rho0_f * gdx / c02;
                                    dr_r += delta_f * h * c0 * 2.0f * psi * Vj * (-dw) / r_r;
                                }
                            }
                        }

                        // Float4 pair contribution
                        if (r_4 > r_min_f) {
                            float dw = wendland_dw_f32(r_4, h, alpha);
                            if (dw != 0.0f) {
                                Float4 velj = vel_vol_s[j];
                                float ex = dx_4 / r_4, ey = dy_4 / r_4, ez = dz_4 / r_4;
                                float uL = veli.x * ex + veli.y * ey + veli.z * ez;
                                float rj = rho0_f + posj.w;
                                float pj = c02 * posj.w;
                                float uR = velj.x * ex + velj.y * ey + velj.z * ez;
                                float Vj = velj.w;
                                float gdx = gx * dx_4 + gy * dy_4 + gz * dz_4;
                                float rbar = 0.5f * (ri_f4 + rj);
                                float du = uL - uR;
                                float beta = p.limiter ? std::fmin(3.0f * std::fmax(du, 0.0f) / c0, 1.0f) : 1.0f;
                                float pim = pi_f4, pjm = pj;
                                if (p.pfloor_on) {
                                    if (pim < pf) pim = pf;
                                    if (pjm < pf) pjm = pf;
                                }
                                float pstar = (rj * pim + ri_f4 * pjm) / (ri_f4 + rj) + 0.5f * beta * rbar * c0 * du;
                                float fp = 2.0f * pstar * Vj * dw / ri_f4;
                                float fv = 2.0f * mu * Vj * dw / (r_4 * ri_f4);
                                float pax, pay, paz;
                                if (p.visc_form == 1) {
                                    float cc = 5.0f * fv * ((veli.x - velj.x) * ex + (veli.y - velj.y) * ey + (veli.z - velj.z) * ez);
                                    pax = (fp + cc) * ex; pay = (fp + cc) * ey; paz = (fp + cc) * ez;
                                } else {
                                    pax = fp * ex + fv * (veli.x - velj.x);
                                    pay = fp * ey + fv * (veli.y - velj.y);
                                    paz = fp * ez + fv * (veli.z - velj.z);
                                }
                                fx_4 += pax; fy_4 += pay; fz_4 += paz;
                                float dP = (pi_f4 - pj) + rbar * gdx;
                                float ustar = 0.5f * (uL + uR) + 0.5f * dP / (rbar * c0);
                                dr_4 += 2.0f * ri_f4 * Vj * (uL - ustar) * (-dw);
                                if (p.delta > 0.0) {
                                    float psi = (rj - ri_f4) - rho0_f * gdx / c02;
                                    dr_4 += delta_f * h * c0 * 2.0f * psi * Vj * (-dw) / r_4;
                                }
                            }
                        }
                    }
                }
            }
        }
        ax_ref[i] = static_cast<double>(fx_r) + p.gx;
        ay_ref[i] = static_cast<double>(fy_r) + p.gy;
        az_ref[i] = static_cast<double>(fz_r) + p.gz;
        drho_ref[i] = static_cast<double>(dr_r);

        ax_f4[i] = static_cast<double>(fx_4) + p.gx;
        ay_f4[i] = static_cast<double>(fy_4) + p.gy;
        az_f4[i] = static_cast<double>(fz_4) + p.gz;
        drho_f4[i] = static_cast<double>(dr_4);
    }

    out->total_pairs_ref = total_pairs_ref;
    out->total_pairs_f4 = total_pairs_f4;
    out->missed_pairs = missed_pairs;
    out->extra_pairs = extra_pairs;
    out->max_dr_over_dp = max_dr_over_dp;

    // Step 2: Symplectic kick v' = v + dt * a_ref, then ps_wcsph_density_rate_f32.
    std::vector<double> vx_k(n), vy_k(n), vz_k(n);
    std::vector<Float4> vel_vol_k(n);
    for (uint32_t i = 0; i < n; ++i) {
        vx_k[i] = vx_s[i] + p.dt * ax_ref[i];
        vy_k[i] = vy_s[i] + p.dt * ay_ref[i];
        vz_k[i] = vz_s[i] + p.dt * az_ref[i];
        vel_vol_k[i] = {
            static_cast<float>(vx_k[i]),
            static_cast<float>(vy_k[i]),
            static_cast<float>(vz_k[i]),
            vel_vol_s[i].w
        };
    }

    std::vector<double> drho_k_ref(n), drho_k_f4(n);
    for (uint32_t i = 0; i < n; ++i) {
        double xi = x_s[i], yi = y_s[i], zi = z_s[i];
        float ui_r = static_cast<float>(vx_k[i]), vi_r = static_cast<float>(vy_k[i]), wi_r = static_cast<float>(vz_k[i]);
        float ri_r = static_cast<float>(rho_s[i]);
        float pi_r = c02 * static_cast<float>(rho_s[i] - p.rho0);

        Float4 posi = pos_drho_s[i];
        Float4 veli = vel_vol_k[i];
        float ri_f4 = rho0_f + posi.w;
        float pi_f4 = c02 * posi.w;

        float dr_r = 0.0f, dr_4 = 0.0f;
        int32_t cxi = cx_s[i], cyi = cy_s[i], czi = cz_s[i];

        for (int32_t dcz = -1; dcz <= 1; ++dcz) {
            int32_t kz = czi + dcz;
            if (kz < 0 || kz >= p.nz) continue;
            float off_z = static_cast<float>(dcz) * cell_f32;
            for (int32_t dcy = -1; dcy <= 1; ++dcy) {
                int32_t ky = cyi + dcy;
                if (ky < 0 || ky >= p.ny) continue;
                float off_y = static_cast<float>(dcy) * cell_f32;
                for (int32_t dcx = -1; dcx <= 1; ++dcx) {
                    int32_t kx = cxi + dcx;
                    if (kx < 0 || kx >= p.nx) continue;
                    float off_x = static_cast<float>(dcx) * cell_f32;
                    size_t key = static_cast<size_t>(kx) +
                                 static_cast<size_t>(p.nx) * (static_cast<size_t>(ky) +
                                 static_cast<size_t>(p.ny) * static_cast<size_t>(kz));
                    uint32_t s0 = g0.cell_start[key];
                    uint32_t s1 = g0.cell_end[key];
                    for (uint32_t j = s0; j < s1; ++j) {
                        if (j == i) continue;
                        double dxd = x_s[j] - xi, dyd = y_s[j] - yi, dzd = z_s[j] - zi;
                        float dx_r = static_cast<float>(dxd), dy_r = static_cast<float>(dyd), dz_r = static_cast<float>(dzd);
                        float r_r = std::sqrt(dx_r * dx_r + dy_r * dy_r + dz_r * dz_r);
                        if (r_r > r_min_f) {
                            float dw = wendland_dw_f32(r_r, h, alpha);
                            if (dw != 0.0f) {
                                float ex = dx_r / r_r, ey = dy_r / r_r, ez = dz_r / r_r;
                                float uL = ui_r * ex + vi_r * ey + wi_r * ez;
                                float rj = static_cast<float>(rho_s[j]);
                                float pj = c02 * static_cast<float>(rho_s[j] - p.rho0);
                                float uR = static_cast<float>(vx_k[j]) * ex + static_cast<float>(vy_k[j]) * ey + static_cast<float>(vz_k[j]) * ez;
                                float Vj = mass / rj;
                                float gdx = gx * dx_r + gy * dy_r + gz * dz_r;
                                float rbar = 0.5f * (ri_r + rj);
                                float dP = (pi_r - pj) + rbar * gdx;
                                float ustar = 0.5f * (uL + uR) + 0.5f * dP / (rbar * c0);
                                dr_r += 2.0f * ri_r * Vj * (uL - ustar) * (-dw);
                                if (p.delta > 0.0) {
                                    float psi = (rj - ri_r) - rho0_f * gdx / c02;
                                    dr_r += delta_f * h * c0 * 2.0f * psi * Vj * (-dw) / r_r;
                                }
                            }
                        }

                        Float4 posj = pos_drho_s[j];
                        float dx_4 = (posj.x - posi.x) + off_x;
                        float dy_4 = (posj.y - posi.y) + off_y;
                        float dz_4 = (posj.z - posi.z) + off_z;
                        float r_4 = std::sqrt(dx_4 * dx_4 + dy_4 * dy_4 + dz_4 * dz_4);
                        if (r_4 > r_min_f) {
                            float dw = wendland_dw_f32(r_4, h, alpha);
                            if (dw != 0.0f) {
                                Float4 velj = vel_vol_k[j];
                                float ex = dx_4 / r_4, ey = dy_4 / r_4, ez = dz_4 / r_4;
                                float uL = veli.x * ex + veli.y * ey + veli.z * ez;
                                float rj = rho0_f + posj.w;
                                float pj = c02 * posj.w;
                                float uR = velj.x * ex + velj.y * ey + velj.z * ez;
                                float Vj = velj.w;
                                float gdx = gx * dx_4 + gy * dy_4 + gz * dz_4;
                                float rbar = 0.5f * (ri_f4 + rj);
                                float dP = (pi_f4 - pj) + rbar * gdx;
                                float ustar = 0.5f * (uL + uR) + 0.5f * dP / (rbar * c0);
                                dr_4 += 2.0f * ri_f4 * Vj * (uL - ustar) * (-dw);
                                if (p.delta > 0.0) {
                                    float psi = (rj - ri_f4) - rho0_f * gdx / c02;
                                    dr_4 += delta_f * h * c0 * 2.0f * psi * Vj * (-dw) / r_4;
                                }
                            }
                        }
                    }
                }
            }
        }
        drho_k_ref[i] = static_cast<double>(dr_r);
        drho_k_f4[i] = static_cast<double>(dr_4);
    }

    // Step 3: Post-drift positions x' = x + dt * v_k, rho' = rho + dt * drho_k_ref,
    // then ps_particle_shift_map_f32 (fluid-fluid part).
    // Reference uses true post-drift grid g1; Step 2 float4 REUSES step-start cells g0!
    std::vector<double> x_d(n), y_d(n), z_d(n), rho_d(n);
    std::vector<Float4> pos_drho_d(n);
    std::vector<float> vol_d(n);
    double max_drift = 0.0;
    for (uint32_t i = 0; i < n; ++i) {
        double dx_step = p.dt * vx_k[i];
        double dy_step = p.dt * vy_k[i];
        double dz_step = p.dt * vz_k[i];
        double drift = std::sqrt(dx_step * dx_step + dy_step * dy_step + dz_step * dz_step);
        if (drift > max_drift) max_drift = drift;

        x_d[i] = x_s[i] + dx_step;
        y_d[i] = y_s[i] + dy_step;
        z_d[i] = z_s[i] + dz_step;
        rho_d[i] = rho_s[i] + p.dt * drho_k_ref[i];

        // Relative to STEP-START cell origin (no re-sort for shift!)
        double rx = x_d[i] - (p.ox + static_cast<double>(cx_s[i]) * p.cell);
        double ry = y_d[i] - (p.oy + static_cast<double>(cy_s[i]) * p.cell);
        double rz = z_d[i] - (p.oz + static_cast<double>(cz_s[i]) * p.cell);
        pos_drho_d[i] = {
            static_cast<float>(rx),
            static_cast<float>(ry),
            static_cast<float>(rz),
            static_cast<float>(rho_d[i] - p.rho0)
        };
        vol_d[i] = static_cast<float>(p.mass / rho_d[i]);
    }
    out->max_drift_over_cell = max_drift / p.cell;

    // Build exact post-drift grid g1 to find true post-drift neighbours for reference.
    Grid g1;
    g1.build(x_d.data(), y_d.data(), z_d.data(), n, p.ox, p.oy, p.oz, p.cell, p.nx, p.ny, p.nz);

    std::vector<double> sx_ref(n), sy_ref(n), sz_ref(n), gam_ref(n);
    std::vector<double> sx_f4(n), sy_f4(n), sz_f4(n), gam_f4(n);
    uint64_t drift_total_ref = 0, drift_missed = 0, drift_extra = 0;
    double drift_max_dr_over_dp = 0.0;

    for (uint32_t i = 0; i < n; ++i) {
        // Reference shift using true post-drift grid g1
        double xi = x_d[i], yi = y_d[i], zi = z_d[i];
        float sum_r = static_cast<float>(p.mass / rho_d[i] * p.alpha);
        float sgx_r = 0.0f, sgy_r = 0.0f, sgz_r = 0.0f;
        float scx_r = 0.0f, scy_r = 0.0f, scz_r = 0.0f;
        int32_t cxi1 = g1.cx[i], cyi1 = g1.cy[i], czi1 = g1.cz[i];
        int32_t cxi0 = cx_s[i], cyi0 = cy_s[i], czi0 = cz_s[i];

        for (int32_t dcz = -1; dcz <= 1; ++dcz) {
            int32_t kz = czi1 + dcz;
            if (kz < 0 || kz >= p.nz) continue;
            for (int32_t dcy = -1; dcy <= 1; ++dcy) {
                int32_t ky = cyi1 + dcy;
                if (ky < 0 || ky >= p.ny) continue;
                for (int32_t dcx = -1; dcx <= 1; ++dcx) {
                    int32_t kx = cxi1 + dcx;
                    if (kx < 0 || kx >= p.nx) continue;
                    size_t key = static_cast<size_t>(kx) +
                                 static_cast<size_t>(p.nx) * (static_cast<size_t>(ky) +
                                 static_cast<size_t>(p.ny) * static_cast<size_t>(kz));
                    uint32_t s0 = g1.cell_start[key];
                    uint32_t s1 = g1.cell_end[key];
                    for (uint32_t slot = s0; slot < s1; ++slot) {
                        uint32_t j = g1.order[slot];
                        if (j == i) continue;
                        double dxd = x_d[j] - xi, dyd = y_d[j] - yi, dzd = z_d[j] - zi;
                        double r_d = std::sqrt(dxd * dxd + dyd * dyd + dzd * dzd);
                        if (r_d > r_min_d && r_d < r_max_d) {
                            drift_total_ref++;
                            // Check if j is in step-start 27-cell stencil of i
                            int32_t dc_x0 = cx_s[j] - cxi0;
                            int32_t dc_y0 = cy_s[j] - cyi0;
                            int32_t dc_z0 = cz_s[j] - czi0;
                            if (std::abs(dc_x0) > 1 || std::abs(dc_y0) > 1 || std::abs(dc_z0) > 1) {
                                drift_missed++;
                            } else {
                                float dx4 = (pos_drho_d[j].x - pos_drho_d[i].x) + static_cast<float>(dc_x0) * cell_f32;
                                float dy4 = (pos_drho_d[j].y - pos_drho_d[i].y) + static_cast<float>(dc_y0) * cell_f32;
                                float dz4 = (pos_drho_d[j].z - pos_drho_d[i].z) + static_cast<float>(dc_z0) * cell_f32;
                                float r4 = std::sqrt(dx4 * dx4 + dy4 * dy4 + dz4 * dz4);
                                double err = std::abs(static_cast<double>(r4) - r_d) / p.dp;
                                if (err > drift_max_dr_over_dp) drift_max_dr_over_dp = err;
                                if (!(r4 > r_min_f && r4 < r_max_f)) drift_missed++;
                            }
                        }

                        float dx_r = static_cast<float>(dxd), dy_r = static_cast<float>(dyd), dz_r = static_cast<float>(dzd);
                        float r_r = std::sqrt(dx_r * dx_r + dy_r * dy_r + dz_r * dz_r);
                        if (r_r <= r_min_f || r_r >= r_max_f) continue;
                        float Vj = mass / static_cast<float>(rho_d[j]);
                        float W = wendland_w_f32(r_r, h, alpha);
                        float dw = wendland_dw_f32(r_r, h, alpha);
                        sum_r += Vj * W;
                        float g = -Vj * dw / r_r;
                        float q = W / w_dp_f;
                        float t = 1.0f + 0.2f * q * q * q * q;
                        sgx_r += g * dx_r; sgy_r += g * dy_r; sgz_r += g * dz_r;
                        scx_r += g * t * dx_r; scy_r += g * t * dy_r; scz_r += g * t * dz_r;
                    }
                }
            }
        }
        gam_ref[i] = static_cast<double>(sum_r);
        finalize_shift(gam_ref[i], sgx_r, sgy_r, sgz_r, scx_r, scy_r, scz_r,
                       vx_k[i], vy_k[i], vz_k[i], p, sx_ref[i], sy_ref[i], sz_ref[i]);

        // Float4 shift using STEP-START grid g0
        Float4 posi = pos_drho_d[i];
        float sum_4 = vol_d[i] * alpha;
        float sgx_4 = 0.0f, sgy_4 = 0.0f, sgz_4 = 0.0f;
        float scx_4 = 0.0f, scy_4 = 0.0f, scz_4 = 0.0f;

        for (int32_t dcz = -1; dcz <= 1; ++dcz) {
            int32_t kz = czi0 + dcz;
            if (kz < 0 || kz >= p.nz) continue;
            float off_z = static_cast<float>(dcz) * cell_f32;
            for (int32_t dcy = -1; dcy <= 1; ++dcy) {
                int32_t ky = cyi0 + dcy;
                if (ky < 0 || ky >= p.ny) continue;
                float off_y = static_cast<float>(dcy) * cell_f32;
                for (int32_t dcx = -1; dcx <= 1; ++dcx) {
                    int32_t kx = cxi0 + dcx;
                    if (kx < 0 || kx >= p.nx) continue;
                    float off_x = static_cast<float>(dcx) * cell_f32;
                    size_t key = static_cast<size_t>(kx) +
                                 static_cast<size_t>(p.nx) * (static_cast<size_t>(ky) +
                                 static_cast<size_t>(p.ny) * static_cast<size_t>(kz));
                    uint32_t s0 = g0.cell_start[key];
                    uint32_t s1 = g0.cell_end[key];
                    for (uint32_t j = s0; j < s1; ++j) {
                        if (j == i) continue;
                        Float4 posj = pos_drho_d[j];
                        float dx_4 = (posj.x - posi.x) + off_x;
                        float dy_4 = (posj.y - posi.y) + off_y;
                        float dz_4 = (posj.z - posi.z) + off_z;
                        float r_4 = std::sqrt(dx_4 * dx_4 + dy_4 * dy_4 + dz_4 * dz_4);
                        if (r_4 <= r_min_f || r_4 >= r_max_f) continue;

                        double dxd = x_d[j] - xi, dyd = y_d[j] - yi, dzd = z_d[j] - zi;
                        double r_d = std::sqrt(dxd * dxd + dyd * dyd + dzd * dzd);
                        if (!(r_d > r_min_d && r_d < r_max_d)) drift_extra++;

                        float Vj = vol_d[j];
                        float W = wendland_w_f32(r_4, h, alpha);
                        float dw = wendland_dw_f32(r_4, h, alpha);
                        sum_4 += Vj * W;
                        float g = -Vj * dw / r_4;
                        float q = W / w_dp_f;
                        float t = 1.0f + 0.2f * q * q * q * q;
                        sgx_4 += g * dx_4; sgy_4 += g * dy_4; sgz_4 += g * dz_4;
                        scx_4 += g * t * dx_4; scy_4 += g * t * dy_4; scz_4 += g * t * dz_4;
                    }
                }
            }
        }
        gam_f4[i] = static_cast<double>(sum_4);
        finalize_shift(gam_f4[i], sgx_4, sgy_4, sgz_4, scx_4, scy_4, scz_4,
                       vx_k[i], vy_k[i], vz_k[i], p, sx_f4[i], sy_f4[i], sz_f4[i]);
    }

    out->drift_total_pairs_ref = drift_total_ref;
    out->drift_missed_pairs = drift_missed;
    out->drift_extra_pairs = drift_extra;
    out->drift_max_dr_over_dp = drift_max_dr_over_dp;

    // Aggregate error statistics.
    std::vector<double> a_abs(n), drho_abs(n), drho_k_abs(n), shift_abs_dp(n), shift_rel;
    double a_sq_sum = 0.0, drho_sq_sum = 0.0, drho_k_sq_sum = 0.0;
    double shift_max_no_flip = 0.0, shift_max_ref_dp = 0.0, shift_gam_max = 0.0;
    uint64_t class_flips = 0;

    uint64_t int_count = 0;
    double int_a_diff_max = 0.0, int_a_f4_max = 0.0, int_a_ref_max = 0.0, int_drho_diff_max = 0.0;

    for (uint32_t i = 0; i < n; ++i) {
        double dax = ax_f4[i] - ax_ref[i];
        double day = ay_f4[i] - ay_ref[i];
        double daz = az_f4[i] - az_ref[i];
        double da = std::sqrt(dax * dax + day * day + daz * daz);
        a_abs[i] = da;
        double a_mag2 = ax_ref[i] * ax_ref[i] + ay_ref[i] * ay_ref[i] + az_ref[i] * az_ref[i];
        a_sq_sum += a_mag2;

        double ddr = std::abs(drho_f4[i] - drho_ref[i]);
        drho_abs[i] = ddr;
        drho_sq_sum += drho_ref[i] * drho_ref[i];

        double ddrk = std::abs(drho_k_f4[i] - drho_k_ref[i]);
        drho_k_abs[i] = ddrk;
        drho_k_sq_sum += drho_k_ref[i] * drho_k_ref[i];

        double dsx = sx_f4[i] - sx_ref[i];
        double dsy = sy_f4[i] - sy_ref[i];
        double dsz = sz_f4[i] - sz_ref[i];
        double ds_dp = std::sqrt(dsx * dsx + dsy * dsy + dsz * dsz) / p.dp;
        shift_abs_dp[i] = ds_dp;

        double s_ref_dp = std::sqrt(sx_ref[i] * sx_ref[i] + sy_ref[i] * sy_ref[i] + sz_ref[i] * sz_ref[i]) / p.dp;
        if (s_ref_dp > shift_max_ref_dp) shift_max_ref_dp = s_ref_dp;
        if (s_ref_dp > 1e-6) shift_rel.push_back(ds_dp / s_ref_dp);

        int c_ref = shift_class(gam_ref[i], p.surf_lo, p.surf_hi);
        int c_f4 = shift_class(gam_f4[i], p.surf_lo, p.surf_hi);
        if (c_ref != c_f4) {
            class_flips++;
        } else {
            if (ds_dp > shift_max_no_flip) shift_max_no_flip = ds_dp;
        }
        double dg = std::abs(gam_f4[i] - gam_ref[i]);
        if (dg > shift_gam_max) shift_gam_max = dg;

        if (int_s[i]) {
            int_count++;
            if (da > int_a_diff_max) int_a_diff_max = da;
            double af4 = std::sqrt(ax_f4[i] * ax_f4[i] + ay_f4[i] * ay_f4[i] + az_f4[i] * az_f4[i]);
            double aref = std::sqrt(a_mag2);
            if (af4 > int_a_f4_max) int_a_f4_max = af4;
            if (aref > int_a_ref_max) int_a_ref_max = aref;
            if (ddr > int_drho_diff_max) int_drho_diff_max = ddr;
        }
    }

    double a_rms = std::sqrt(a_sq_sum / std::max<uint32_t>(n, 1));
    double drho_rms = std::sqrt(drho_sq_sum / std::max<uint32_t>(n, 1));
    double drho_k_rms = std::sqrt(drho_k_sq_sum / std::max<uint32_t>(n, 1));

    std::sort(a_abs.begin(), a_abs.end());
    std::sort(drho_abs.begin(), drho_abs.end());
    std::sort(drho_k_abs.begin(), drho_k_abs.end());
    std::sort(shift_abs_dp.begin(), shift_abs_dp.end());
    std::sort(shift_rel.begin(), shift_rel.end());

    out->a_scale_rms = a_rms;
    out->a_abs_median = quantile_sorted(a_abs, 0.50);
    out->a_abs_p99 = quantile_sorted(a_abs, 0.99);
    out->a_abs_max = a_abs.empty() ? 0.0 : a_abs.back();
    if (a_rms > 0.0) {
        out->a_rel_median = out->a_abs_median / a_rms;
        out->a_rel_p99 = out->a_abs_p99 / a_rms;
        out->a_rel_max = out->a_abs_max / a_rms;
    }

    out->drho_scale_rms = drho_rms;
    out->drho_abs_median = quantile_sorted(drho_abs, 0.50);
    out->drho_abs_p99 = quantile_sorted(drho_abs, 0.99);
    out->drho_abs_max = drho_abs.empty() ? 0.0 : drho_abs.back();
    if (drho_rms > 0.0) {
        out->drho_rel_median = out->drho_abs_median / drho_rms;
        out->drho_rel_p99 = out->drho_abs_p99 / drho_rms;
        out->drho_rel_max = out->drho_abs_max / drho_rms;
    }

    out->drho_kick_scale_rms = drho_k_rms;
    out->drho_kick_abs_median = quantile_sorted(drho_k_abs, 0.50);
    out->drho_kick_abs_p99 = quantile_sorted(drho_k_abs, 0.99);
    out->drho_kick_abs_max = drho_k_abs.empty() ? 0.0 : drho_k_abs.back();
    if (drho_k_rms > 0.0) {
        out->drho_kick_rel_median = out->drho_kick_abs_median / drho_k_rms;
        out->drho_kick_rel_p99 = out->drho_kick_abs_p99 / drho_k_rms;
        out->drho_kick_rel_max = out->drho_kick_abs_max / drho_k_rms;
    }

    out->shift_abs_dp_median = quantile_sorted(shift_abs_dp, 0.50);
    out->shift_abs_dp_p99 = quantile_sorted(shift_abs_dp, 0.99);
    out->shift_abs_dp_max = shift_abs_dp.empty() ? 0.0 : shift_abs_dp.back();
    out->shift_abs_dp_max_no_flip = shift_max_no_flip;
    out->shift_rel_median = quantile_sorted(shift_rel, 0.50);
    out->shift_rel_p99 = quantile_sorted(shift_rel, 0.99);
    out->shift_rel_max = shift_rel.empty() ? 0.0 : shift_rel.back();
    out->shift_max_ref_dp = shift_max_ref_dp;
    out->shift_active_count = shift_rel.size();
    out->shift_class_flips = class_flips;
    out->shift_gamma_abs_max = shift_gam_max;

    out->interior_count = int_count;
    out->interior_a_diff_max = int_a_diff_max;
    out->interior_a_f4_max = int_a_f4_max;
    out->interior_a_ref_max = int_a_ref_max;
    out->interior_drho_diff_max = int_drho_diff_max;
    out->interior_p_err_dp_pa = p.rho0 * p.dp * int_a_diff_max;
    out->interior_p_err_col_pa = p.rho0 * col_height_m * int_a_diff_max;

    return 0;
}

}  // extern "C"
