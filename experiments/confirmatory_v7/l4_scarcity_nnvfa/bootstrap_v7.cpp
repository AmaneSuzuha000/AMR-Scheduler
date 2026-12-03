#include <cstdint>

#if defined(_WIN32)
#define P03_EXPORT __declspec(dllexport)
#else
#define P03_EXPORT
#endif

extern "C" P03_EXPORT void paired_means(const double* data, const std::int64_t* sample,
                                        int clusters, int resamples, double* means) {
    for (int i = 0; i < resamples; ++i) {
        double sum = 0.0;
        for (int j = 0; j < clusters; ++j) {
            sum += data[sample[i * clusters + j]];
        }
        means[i] = sum / clusters;
    }
}
