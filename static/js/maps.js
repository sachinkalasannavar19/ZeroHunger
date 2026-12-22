/*
 * static/js/maps.js
 * Shared Leaflet + OpenStreetMap helper for Surplus Food Connect.
 * Handles:
 *   - 'picker' mode: click-to-pin + GPS button (Add/Edit Donation, Profile)
 *   - 'nearby' mode: NGO pin + search radius circle + nearby food markers (NGO Dashboard)
 *   - 'detail' mode: read-only single pin (Donation Details, Admin NGO preview)
 */

(function () {
    'use strict';

    // Convert a string/number into a valid finite number, or return the fallback.
    function toFiniteNumber(value, fallback) {
        if (value === null || value === undefined || value === '') {
            return fallback;
        }
        const parsed = Number(value);
        return Number.isFinite(parsed) ? parsed : fallback;
    }

    // Escape plain text before inserting into Leaflet popup HTML.
    function escapeHtml(text) {
        const div = document.createElement('div');
        div.textContent = text === null || text === undefined ? '' : String(text);
        return div.innerHTML;
    }

    // Show a friendly non-blocking banner if Leaflet or map tiles fail to load.
    function showMapMessage(container, message) {
        if (!container || !container.parentNode) {
            return;
        }
        let alertBox = container.parentNode.querySelector('.sfc-map-error');
        if (!alertBox) {
            alertBox = document.createElement('div');
            alertBox.className = 'sfc-map-error alert alert-warning py-2 px-3 small mt-2 mb-0';
            alertBox.setAttribute('role', 'alert');
            container.insertAdjacentElement('afterend', alertBox);
        }
        alertBox.textContent = message;
    }

    // Safely call invalidateSize so maps inside responsive or toggled containers render cleanly.
    function scheduleInvalidate(map) {
        setTimeout(function () {
            map.invalidateSize();
        }, 150);
    }

    // Main initializer for any element with [data-sfc-map] (or called directly via window.initSfcMap).
    function initSfcMap(container) {
        if (!container) {
            return null;
        }

        // Guard against initializing the same map container twice.
        if (container._sfcMap || container._leaflet_id) {
            return container._sfcMap || null;
        }

        // Ensure the map container always has a visible height.
        if (!container.style.height && container.offsetHeight === 0) {
            container.style.height = '280px';
        }

        // If Leaflet JS failed to load (e.g. offline), show a friendly message instead of crashing.
        if (typeof L === 'undefined') {
            showMapMessage(
                container,
                'Map library could not load. Please check your internet connection and refresh the page.'
            );
            return null;
        }

        const mode = container.dataset.sfcMap || 'detail';
        const fallbackLat = toFiniteNumber(container.dataset.defaultLat, 15.3692);
        const fallbackLng = toFiniteNumber(container.dataset.defaultLng, 76.0044);
        const startLat = toFiniteNumber(container.dataset.lat, fallbackLat);
        const startLng = toFiniteNumber(container.dataset.lng, fallbackLng);
        const zoom = toFiniteNumber(container.dataset.zoom, mode === 'nearby' ? 13 : 14);

        const map = L.map(container).setView([startLat, startLng], zoom);
        container._sfcMap = map;

        // Add OpenStreetMap tiles with required visible attribution.
        const tiles = L.tileLayer('https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png', {
            maxZoom: 19,
            attribution: '&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a> contributors'
        });

        let tileErrorShown = false;
        tiles.on('tileerror', function () {
            if (!tileErrorShown) {
                tileErrorShown = true;
                showMapMessage(
                    container,
                    'Map tiles could not be loaded right now. You can still use coordinates or try refreshing.'
                );
            }
        });
        tiles.addTo(map);

        // Fix sizing once layout settles and whenever tabs/modals/window resize.
        scheduleInvalidate(map);
        window.addEventListener('resize', function () {
            map.invalidateSize();
        });
        document.addEventListener('shown.bs.tab', function () {
            scheduleInvalidate(map);
        });
        document.addEventListener('shown.bs.modal', function () {
            scheduleInvalidate(map);
        });
        document.addEventListener('shown.bs.collapse', function () {
            scheduleInvalidate(map);
        });

        if (mode === 'picker') {
            setupPickerMode(map, container);
        } else if (mode === 'nearby') {
            setupNearbyMode(map, container, startLat, startLng);
        } else {
            L.marker([startLat, startLng]).addTo(map);
        }

        return map;
    }

    // Mode 1: Interactive pin picker + "Use my current location" button.
    function setupPickerMode(map, container) {
        const latInput = document.getElementById(container.dataset.latInput || 'id_lat');
        const lngInput = document.getElementById(container.dataset.lngInput || 'id_lng');
        const pinStatus = document.getElementById(container.dataset.statusEl || 'pin-status');
        const gpsWarning = document.getElementById(container.dataset.warningEl || 'gps-warning');
        const gpsBtn = document.getElementById(container.dataset.gpsBtn || 'use-gps-btn');

        let marker = null;

        function setPin(lat, lng) {
            if (marker) {
                marker.setLatLng([lat, lng]);
            } else {
                marker = L.marker([lat, lng]).addTo(map);
            }
            if (latInput) {
                latInput.value = lat.toFixed(6);
            }
            if (lngInput) {
                lngInput.value = lng.toFixed(6);
            }
            if (pinStatus) {
                pinStatus.textContent = 'Pinned at: ' + lat.toFixed(5) + ', ' + lng.toFixed(5);
            }
        }

        function showGpsWarning(text) {
            if (gpsWarning) {
                gpsWarning.textContent = text;
                gpsWarning.classList.remove('d-none');
            }
        }

        function hideGpsWarning() {
            if (gpsWarning) {
                gpsWarning.classList.add('d-none');
            }
        }

        // Restore saved pin if the form already has valid lat/lng values.
        if (latInput && lngInput && latInput.value !== '' && lngInput.value !== '') {
            const savedLat = toFiniteNumber(latInput.value, NaN);
            const savedLng = toFiniteNumber(lngInput.value, NaN);
            if (Number.isFinite(savedLat) && Number.isFinite(savedLng)) {
                setPin(savedLat, savedLng);
                map.setView([savedLat, savedLng], 15);
            }
        }

        // Drop or move the pin whenever the user clicks on the map.
        map.on('click', function (event) {
            setPin(event.latlng.lat, event.latlng.lng);
            hideGpsWarning();
        });

        // Handle "Use my current location" GPS button with accuracy and error checks.
        if (gpsBtn) {
            gpsBtn.addEventListener('click', function () {
                if (!navigator.geolocation) {
                    showGpsWarning('Your browser does not support GPS location. Please click the map to drop a pin.');
                    return;
                }

                if (pinStatus) {
                    pinStatus.textContent = 'Detecting your current location...';
                }
                hideGpsWarning();

                navigator.geolocation.getCurrentPosition(
                    function (position) {
                        const lat = position.coords.latitude;
                        const lng = position.coords.longitude;
                        const accuracyMeters = Math.round(position.coords.accuracy);

                        setPin(lat, lng);
                        map.setView([lat, lng], 16);
                        if (pinStatus) {
                            pinStatus.textContent =
                                'Pinned at: ' + lat.toFixed(5) + ', ' + lng.toFixed(5) +
                                ' (accuracy: ±' + accuracyMeters + ' m)';
                        }

                        // Warn when accuracy is worse than 1000 m (common on laptops/desktops).
                        if (accuracyMeters > 1000) {
                            showGpsWarning(
                                'Location accuracy is low (±' + accuracyMeters +
                                ' m). Please click the map to adjust the exact pin.'
                            );
                        }
                    },
                    function (error) {
                        let friendly = 'Could not read your location. Please click the map to drop a pin.';
                        if (error && error.code === error.PERMISSION_DENIED) {
                            friendly = 'Location permission was denied. Allow location access or click the map to drop a pin.';
                        } else if (error && error.code === error.TIMEOUT) {
                            friendly = 'Location request timed out. Please try again or click the map to drop a pin.';
                        } else if (error && error.code === error.POSITION_UNAVAILABLE) {
                            friendly = 'Location information is unavailable right now. Please click the map to drop a pin.';
                        }
                        if (pinStatus) {
                            pinStatus.textContent = friendly;
                        }
                        showGpsWarning(friendly);
                    },
                    { enableHighAccuracy: true, timeout: 10000 }
                );
            });
        }
    }

    // Mode 2: NGO Dashboard map with NGO marker, radius circle, and nearby food pins.
    function setupNearbyMode(map, container, ngoLat, ngoLng) {
        const radiusKm = toFiniteNumber(container.dataset.radiusKm, 5);

        // Draw search radius circle around the NGO's saved location.
        L.circle([ngoLat, ngoLng], {
            radius: radiusKm * 1000,
            color: '#2E7D32',
            fillColor: '#2E7D32',
            fillOpacity: 0.08,
            weight: 1.5
        }).addTo(map);

        // Mark the NGO's own location.
        L.marker([ngoLat, ngoLng]).addTo(map)
            .bindPopup('<strong>Your NGO Location</strong>');

        // Safely parse nearby food markers from Django's json_script element.
        const markersScriptId = container.dataset.markersScript || 'nearby-markers-data';
        const markersEl = document.getElementById(markersScriptId);
        if (!markersEl) {
            return;
        }

        let markersData = [];
        try {
            markersData = JSON.parse(markersEl.textContent || '[]');
        } catch (err) {
            showMapMessage(container, 'Could not read nearby listing markers.');
            return;
        }

        markersData.forEach(function (item) {
            const itemLat = toFiniteNumber(item.lat, NaN);
            const itemLng = toFiniteNumber(item.lng, NaN);
            if (!Number.isFinite(itemLat) || !Number.isFinite(itemLng)) {
                return;
            }
            const popupHtml =
                '<strong>' + escapeHtml(item.food_name) + '</strong><br>' +
                escapeHtml(item.servings) + ' servings &bull; ' +
                escapeHtml(item.distance_km) + ' km<br>' +
                escapeHtml(item.time_left);

            L.marker([itemLat, itemLng]).addTo(map).bindPopup(popupHtml);
        });
    }

    // Initialize all maps on the page once the DOM is ready.
    function initAllMaps() {
        const containers = document.querySelectorAll('[data-sfc-map]');
        containers.forEach(function (container) {
            initSfcMap(container);
        });
    }

    if (document.readyState === 'loading') {
        document.addEventListener('DOMContentLoaded', initAllMaps);
    } else {
        initAllMaps();
    }

    // Expose globally in case a template initializes a map dynamically.
    window.initSfcMap = initSfcMap;
})();
