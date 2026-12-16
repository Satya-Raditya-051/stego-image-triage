"""DenStream-style online micro-clustering for extracted image features."""

import math
from statistics import median


class _MicroCluster:
    def __init__(self, cluster_id, vector, timestamp):
        self.cluster_id = cluster_id
        self.weight = 0.0
        self.linear_sum = [0.0] * len(vector)
        self.squared_sum = [0.0] * len(vector)
        self.last_update = timestamp
        self.add(vector, timestamp, 0.0)

    @property
    def center(self):
        return [value / self.weight for value in self.linear_sum]

    def decay_to(self, timestamp, decay):
        elapsed = timestamp - self.last_update
        if elapsed > 0:
            factor = 2 ** (-decay * elapsed)
            self.weight *= factor
            self.linear_sum = [value * factor for value in self.linear_sum]
            self.squared_sum = [value * factor for value in self.squared_sum]
            self.last_update = timestamp

    def radius_after_add(self, vector):
        weight = self.weight + 1
        center = [
            (total + value) / weight
            for total, value in zip(self.linear_sum, vector)
        ]
        variance = sum(
            max(0.0, (total + value * value) / weight - mean * mean)
            for total, value, mean in zip(self.squared_sum, vector, center)
        )
        return math.sqrt(variance)

    def add(self, vector, timestamp, decay):
        self.decay_to(timestamp, decay)
        self.weight += 1
        self.linear_sum = [
            total + value for total, value in zip(self.linear_sum, vector)
        ]
        self.squared_sum = [
            total + value * value for total, value in zip(self.squared_sum, vector)
        ]
        self.last_update = timestamp


class DenStream:
    """Online density micro-clustering with a short bootstrap window.

    Bootstrap vectors establish robust feature scales and initial potential
    clusters. Subsequent points outside those clusters are sent to the
    steganalysis stage as outlier candidates.

    Bootstrap points are reported as "warmup" first. Once the window is full
    (or finish() is called), take_warmup_results() returns their real status.
    """

    def __init__(
        self,
        epsilon=2.5,
        beta=0.2,
        mu=5.0,
        decay=0.01,
        warmup_points=8,
        prune_interval=32,
    ):
        if epsilon <= 0 or not 0 < beta <= 1 or mu <= 0 or decay < 0:
            raise ValueError("Parameter DenStream tidak valid.")
        if warmup_points < 1 or prune_interval < 1:
            raise ValueError("warmup_points dan prune_interval harus positif.")

        self.epsilon = float(epsilon)
        self.beta = float(beta)
        self.mu = float(mu)
        self.decay = float(decay)
        self.warmup_points = int(warmup_points)
        self.prune_interval = int(prune_interval)
        self._warmup = []
        self._warmup_results = []
        self._scales = None
        self._timestamp = 0
        self._next_cluster_id = 1
        self.potential_clusters = []
        self.outlier_clusters = []

    @staticmethod
    def _vector(features):
        if not isinstance(features, (list, tuple)) or len(features) != 4:
            return None
        try:
            vector = [float(value) for value in features]
        except (TypeError, ValueError):
            return None
        return vector if all(math.isfinite(value) for value in vector) else None

    def _normalize(self, vector):
        return [
            (value - center) / scale
            for value, center, scale in zip(vector, self._centers, self._scales)
        ]

    def _initialize(self):
        dimensions = len(self._warmup[0])
        self._centers = [
            median(vector[index] for vector in self._warmup)
            for index in range(dimensions)
        ]
        self._scales = []
        for index, center in enumerate(self._centers):
            mad = median(abs(vector[index] - center) for vector in self._warmup)
            self._scales.append(max(1.4826 * mad, abs(center) * 0.01, 1.0))

        members = []
        for vector in self._warmup:
            normalized = self._normalize(vector)
            cluster, _ = self._closest_fit(
                self.potential_clusters, normalized, self._timestamp
            )
            if cluster is None:
                cluster = self._new_cluster(normalized, self._timestamp)
                self.potential_clusters.append(cluster)
            else:
                cluster.add(normalized, self._timestamp, self.decay)
            members.append((cluster, normalized))
        self._warmup.clear()

        # Titik yang sendirian adalah outlier, sama seperti aturan setelah pemanasan.
        self.outlier_clusters = [c for c in self.potential_clusters if c.weight <= 1]
        self.potential_clusters = [c for c in self.potential_clusters if c.weight > 1]
        for cluster, normalized in members:
            is_outlier = cluster in self.outlier_clusters
            distance = (self._nearest_potential(normalized) if is_outlier
                        else self._distance(cluster.center, normalized))
            self._warmup_results.append({
                "detection_status": "outlier" if is_outlier else "inlier",
                "is_outlier": is_outlier,
                "anomaly_score": distance,
                "cluster_id": cluster.cluster_id,
                "detection_error": None,
            })

    def finish(self):
        """Selesaikan pemanasan jika stream habis sebelum jendelanya penuh."""
        if self._warmup:
            self._initialize()

    def take_warmup_results(self):
        """Status akhir gambar pemanasan, sesuai urutan masuknya. Kosong jika belum siap."""
        results, self._warmup_results = self._warmup_results, []
        return results

    def _nearest_potential(self, vector):
        return min(
            (self._distance(candidate.center, vector)
             for candidate in self.potential_clusters if candidate.weight > 1e-12),
            default=None,
        )

    def _new_cluster(self, vector, timestamp):
        cluster = _MicroCluster(self._next_cluster_id, vector, timestamp)
        self._next_cluster_id += 1
        return cluster

    @staticmethod
    def _distance(left, right):
        return math.sqrt(sum((a - b) ** 2 for a, b in zip(left, right)))

    def _closest_fit(self, clusters, vector, timestamp):
        candidates = []
        for cluster in clusters:
            cluster.decay_to(timestamp, self.decay)
            if cluster.weight <= 1e-12:
                continue
            distance = self._distance(cluster.center, vector)
            if cluster.radius_after_add(vector) <= self.epsilon:
                candidates.append((distance, cluster))
        if not candidates:
            return None, None
        distance, cluster = min(candidates, key=lambda candidate: candidate[0])
        return cluster, distance

    def _prune(self):
        if self._timestamp % self.prune_interval:
            return
        threshold = self.beta * self.mu
        self.potential_clusters = [
            cluster for cluster in self.potential_clusters
            if cluster.weight >= threshold
            or self._timestamp - cluster.last_update < self.prune_interval
        ]
        self.outlier_clusters = [
            cluster for cluster in self.outlier_clusters
            if cluster.weight >= threshold
            or self._timestamp - cluster.last_update < self.prune_interval
        ]

    def process(self, record):
        """Return a copy of a record annotated with its stream-cluster status."""
        vector = self._vector(record.get("features"))
        if vector is None:
            return {
                **record,
                "detection_status": "skipped",
                "is_outlier": None,
                "anomaly_score": None,
                "cluster_id": None,
                "detection_error": "fitur harus berisi empat angka finite",
            }

        self._timestamp += 1
        if self._scales is None:
            self._warmup.append(vector)
            if len(self._warmup) == self.warmup_points:
                self._initialize()
            return {
                **record,
                "detection_status": "warmup",
                "is_outlier": None,
                "anomaly_score": None,
                "cluster_id": None,
                "detection_error": None,
            }

        normalized = self._normalize(vector)
        self._prune()
        cluster, distance = self._closest_fit(
            self.potential_clusters, normalized, self._timestamp
        )
        if cluster is not None:
            cluster.add(normalized, self._timestamp, self.decay)
            return {
                **record,
                "detection_status": "inlier",
                "is_outlier": False,
                "anomaly_score": distance,
                "cluster_id": cluster.cluster_id,
                "detection_error": None,
            }

        nearest_distance = self._nearest_potential(normalized)
        outlier_cluster, _ = self._closest_fit(
            self.outlier_clusters, normalized, self._timestamp
        )
        if outlier_cluster is None:
            outlier_cluster = self._new_cluster(normalized, self._timestamp)
            self.outlier_clusters.append(outlier_cluster)
            is_outlier = True
        else:
            outlier_cluster.add(normalized, self._timestamp, self.decay)
            if outlier_cluster.weight >= self.beta * self.mu:
                self.outlier_clusters.remove(outlier_cluster)
                self.potential_clusters.append(outlier_cluster)
                is_outlier = False
            else:
                is_outlier = True

        return {
            **record,
            "detection_status": "outlier" if is_outlier else "cluster_promoted",
            "is_outlier": is_outlier,
            "anomaly_score": nearest_distance,
            "cluster_id": outlier_cluster.cluster_id,
            "detection_error": None,
        }
