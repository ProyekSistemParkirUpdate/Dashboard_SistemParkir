document.addEventListener("DOMContentLoaded", () => {
    const tbody = document.getElementById("riwayatBody");
    const errorEl = document.getElementById("riwayatError");
    const infoPagination = document.getElementById("infoPagination");
    const btnPrev = document.getElementById("btnPrevPage");
    const btnNext = document.getElementById("btnNextPage");

    const filterStart = document.getElementById("filterStartDate");
    const filterEnd = document.getElementById("filterEndDate");
    const filterStatus = document.getElementById("filterStatus");
    const filterNpm = document.getElementById("filterNpm");
    const filterKodeJurusan = document.getElementById("filterKodeJurusan");

    const PER_PAGE = 10;
    let page = 1;
    let totalPages = 1;
    let sort = "waktu_masuk";
    let order = "desc";

    function formatWaktu(iso) {
        if (!iso) return "-";
        return new Date(iso).toLocaleString("id-ID", {
            day: "2-digit", month: "2-digit", year: "numeric",
            hour: "2-digit", minute: "2-digit",
        });
    }

    function buatSel(teks) {
        const td = document.createElement("td");
        td.textContent = teks ?? "-";
        return td;
    }

    function renderBaris(item) {
        const tr = document.createElement("tr");
        if (item.id) tr.dataset.key = String(item.id);

        const statusUpper = (item.status || "").toUpperCase();
        const selStatus = buatSel(statusUpper);
        selStatus.className = statusUpper === "MASUK"
            ? "riwayat-status-masuk"
            : "riwayat-status-keluar";

        // Nama jurusan adalah teks dari server; render aman via textContent.
        const selJurusan = buatSel(item.nama_jurusan || "-");
        if (item.kode_jurusan) {
            selJurusan.title = `Kode: ${item.kode_jurusan}`;
        }

        tr.append(
            buatSel(formatWaktu(item.waktu_masuk)),
            buatSel(formatWaktu(item.waktu_keluar)),
            selJurusan,
            buatSel(item.npm),
            buatSel(item.nama),
            selStatus,
            buatSel(item.durasi),
        );
        return tr;
    }

    function tampilkanError(pesan) {
        if (!errorEl) return;
        errorEl.hidden = !pesan;
        errorEl.textContent = pesan || "";
    }

    async function loadRiwayat() {
        const params = new URLSearchParams({
            page: String(page),
            per_page: String(PER_PAGE),
            sort,
            order,
        });

        if (filterStart.value) params.set("start_date", filterStart.value);
        if (filterEnd.value) params.set("end_date", filterEnd.value);
        if (filterStatus.value) params.set("status", filterStatus.value);
        if (filterNpm.value.trim()) params.set("npm", filterNpm.value.trim());
        if (filterKodeJurusan?.value.trim()) params.set("kode_jurusan", filterKodeJurusan.value.trim());

        tampilkanError("");
        try {
            const response = await fetch(`/api/v1/riwayat?${params.toString()}`, {
                credentials: "same-origin",
            });
            const result = await response.json();

            if (!response.ok || !result.success) {
                throw new Error(result.message || "Gagal mengambil riwayat parkir.");
            }

            tbody.replaceChildren();

            const rows = Array.isArray(result.data) ? result.data : [];
            if (rows.length === 0) {
                const tr = document.createElement("tr");
                const td = buatSel("Tidak ada data riwayat.");
                td.colSpan = 7;
                td.className = "text-center text-slate-400 py-4";
                tr.appendChild(td);
                tbody.appendChild(tr);
            } else {
                rows.forEach(item => tbody.appendChild(renderBaris(item)));
            }

            const pagination = result.pagination || {};
            totalPages = Math.max(1, pagination.total_pages || 1);
            page = pagination.page || page;
            infoPagination.textContent =
                `Halaman ${page} dari ${totalPages} (${pagination.total_data ?? rows.length} data)`;
            btnPrev.disabled = page <= 1;
            btnNext.disabled = page >= totalPages;
        } catch (error) {
            console.error("Gagal memuat riwayat:", error);
            tampilkanError(error.message || "Gagal memuat riwayat parkir.");
            tbody.replaceChildren();
        }
    }

    document.getElementById("btnTerapkanFilter")?.addEventListener("click", () => {
        if ((filterStart.value && !filterEnd.value) || (!filterStart.value && filterEnd.value)) {
            tampilkanError("Tanggal mulai dan akhir harus diisi bersamaan.");
            return;
        }
        page = 1;
        loadRiwayat();
    });

    document.getElementById("btnResetFilter")?.addEventListener("click", () => {
        filterStart.value = "";
        filterEnd.value = "";
        filterStatus.value = "";
        filterNpm.value = "";
        if (filterKodeJurusan) filterKodeJurusan.value = "";
        sort = "waktu_masuk";
        order = "desc";
        page = 1;
        loadRiwayat();
    });

    document.querySelectorAll("th.sortable").forEach(header => {
        const applySort = () => {
            const field = header.dataset.sort;
            if (sort === field) {
                order = order === "asc" ? "desc" : "asc";
            } else {
                sort = field;
                order = "asc";
            }
            page = 1;
            loadRiwayat();
        };
        header.addEventListener("click", applySort);
        header.addEventListener("keydown", event => {
            if (event.key === "Enter" || event.key === " ") {
                event.preventDefault();
                applySort();
            }
        });
    });

    btnPrev?.addEventListener("click", () => {
        if (page > 1) { page -= 1; loadRiwayat(); }
    });
    btnNext?.addEventListener("click", () => {
        if (page < totalPages) { page += 1; loadRiwayat(); }
    });

    loadRiwayat();
});
