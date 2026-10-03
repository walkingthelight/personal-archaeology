#!/bin/zsh
# Exports the full Photos library to NewSpare with osxphotos, keeping the export database on the internal SSD.
# Project: M2_01 Photos → NewSpare
# Status: paused
# Needs: programs: osxphotos CLI (not installed on this Mac); Photos.app library; external drive: NewSpare

# Destination for exported photos (HDD)
DEST="/Volumes/NewSpare/Photos"

# Location for the osxphotos export database (internal SSD)
EXPORT_DB_DIR="/Users/carlosdeleon/osxphotos_export"
EXPORT_DB="${EXPORT_DB_DIR}/osxphotos_export.db"

# Minimum free space on DEST in MB before we stop.
# 20480 MB ≈ 20 GB. Adjust if you want a different safety margin.
MIN_FREE_MB=20480

# Range of years to process.
# Adjust to roughly match your library span.
YEAR_START=2021
YEAR_END=2030

# osxphotos binary
OSXPHOTOS="osxphotos"

check_space_mb() {
  # Get free space on the DEST volume in MB
  df -Pm "$DEST" | awk 'NR==2 {print $4}'
}

# Ensure export DB directory exists
mkdir -p "$EXPORT_DB_DIR"

echo "Safe full-library export to $DEST"
echo "Export DB will be stored at: $EXPORT_DB"
echo "Will stop when free space on $DEST < ${MIN_FREE_MB} MB (~$((MIN_FREE_MB/1024)) GB)."
echo

for (( year=YEAR_START; year<=YEAR_END; year++ )); do
  for (( month=1; month<=12; month++ )); do
    FREE_MB=$(check_space_mb)
    echo "Free space on $DEST: ${FREE_MB} MB"

    if (( FREE_MB < MIN_FREE_MB )); then
      echo "⚠️  Free space below threshold (${FREE_MB} MB < ${MIN_FREE_MB} MB). Stopping safely."
      exit 0
    fi

    echo "▶ Exporting $year-$month (local files only) ..."

    # Keep the Mac awake while this export runs
    caffeinate -dimsu \
     "$OSXPHOTOS" export "$DEST" \
	--directory "{created.year}/{created.strftime,%m %b}" \
 	--update \
	--retry 3 \
	--skip-live \
	--sidecar XMP \
	--sidecar-drop-ext \
	--album-keyword \
	--person-keyword \
	--exportdb "$EXPORT_DB" \
	--not-missing \
	--query-eval "photo.date.year == $year and photo.date.month == $month"
    rc=$?

    if (( rc != 0 )); then
      echo "❌ osxphotos exited with status $rc for $year-$month. Stopping."
      exit $rc
    fi

    echo "✔ Finished $year-$month."
    echo
  done
done

echo "✅ Completed all years/months in range ${YEAR_START}–${YEAR_END}."