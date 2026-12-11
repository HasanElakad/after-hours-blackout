"""Human costumes used before a Security anomaly reveals itself."""

DISGUISES = tuple(f'disguise-{number:02d}' for number in range(1, 25))

# Earlier releases can render the first twelve names.
LEGACY_DISGUISES = dict(zip(DISGUISES[12:], DISGUISES[:12], strict=True))
