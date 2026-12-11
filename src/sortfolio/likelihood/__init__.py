"""Train and diagnose station-local Bernoulli estimates."""
from .forensics import compare_fits, heldout_counts
from .discipline import acceptance, measure_coverage, sensitivity
from .learn import learn, station_statistics
fit = learn

__all__ = ('acceptance', 'measure_coverage', 'sensitivity', 'compare_fits', 'heldout_counts', 'fit', 'learn', 'station_statistics')
