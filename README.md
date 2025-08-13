# Poland WFS to PostGIS Pipeline

Automated pipeline to extract spatial data from WFS services for all Polish powiats (counties) and store them in a PostGIS database.

## Description

This tool fetches geospatial data from WFS endpoints for Polish administrative districts (powiats) and imports them into a PostgreSQL database with PostGIS extension. The pipeline processes multiple data layers including land parcels, classification contours, land use areas, and their descriptions.

## Requirements

- Python 3.7+
- PostgreSQL with PostGIS extension
- Required Python packages (install via `pip install -r requirements.txt`)

## Setup

1. Clone the repository
2. Install dependencies: `pip install -r requirements.txt`
3. Create a `.env` file with your database credentials:

```
DB_HOST=your_postgres_host
DB_NAME=your_database_name
DB_PORT=your_database_port(5432 by default)
DB_USER=your_username
DB_PASSWORD=your_password
DB_SCHEMA=your_schema_name
```

## Usage

Run the pipeline:

```bash
python pipeline_wfs_to_postgis.py
```

The script will:
- Connect to WFS services for each powiat
- Download spatial data layers
- Calculate centroids for all geometries
- Export data to PostGIS tables organized by powiat and voivodeship

## Data Structure

Each powiat creates a separate table containing:
- Original geometries (EPSG:4326)
- Calculated centroids with X/Y coordinates
- All original attributes from WFS services

## Configuration

The pipeline includes built-in rate limiting and error handling:
- Maximum 3 concurrent requests
- Automatic retries for failed requests
- Batch processing with configurable delays
- Progress checkpoints for recovery

## License

MIT License