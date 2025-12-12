# Use Python 3.12 on Debian Bookworm as the base image
FROM python:3.12-bookworm

# Set the working directory to /backend
WORKDIR /backend

# Install system dependencies
RUN apt-get update && apt-get install -y \
    binutils \
    libproj-dev \
    gdal-bin \
    libgdal-dev \
    && rm -rf /var/lib/apt/lists/*

# Set GDAL environment variables
ENV CPLUS_INCLUDE_PATH=/usr/include/gdal
ENV C_INCLUDE_PATH=/usr/include/gdal

# Print GDAL version for verification
RUN gdalinfo --version
RUN find /usr/lib -name "libgdal.so*" 2>/dev/null

COPY ./requirements.txt .

# Install Python dependencies
RUN pip install --upgrade pip
RUN pip install -r requirements.txt
RUN pip install resend
RUN pip install opensearch-py

# Copy the current directory contents into the container at /backend
COPY . .

# Clean up migrations and cache directories
RUN rm -rf fileoperations/migrations logic/migrations auth/migrations \
    fileoperations/__pycache__ logic/__pycache__ auth/__pycache__

# Expose port 8000 for Django application
EXPOSE 8000

RUN chmod +x entrypoint.sh

ENTRYPOINT ["./entrypoint.sh"]
