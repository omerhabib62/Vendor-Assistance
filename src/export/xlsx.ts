import type ExcelJS from "exceljs";
import type { RunRecord } from "../models.ts";

const BORDER_COLOR = "FFE4E7EC";
const HEADER_FILL = "FFF2F4F7";
const LOW_FILL = "FFDCFCE7";
const LOW_INK = "FF166534";
const WARN_FILL = "FFFEF3C7";
const WARN_INK = "FFB45309";
const BLOCK_FILL = "FFFEE4E2";
const BLOCK_INK = "FFB42318";
const INK = "FF1D2433";
const MUTED = "FF667085";

const thinBorder: Partial<ExcelJS.Borders> = {
  top: { style: "thin", color: { argb: BORDER_COLOR } },
  left: { style: "thin", color: { argb: BORDER_COLOR } },
  bottom: { style: "thin", color: { argb: BORDER_COLOR } },
  right: { style: "thin", color: { argb: BORDER_COLOR } },
};

export async function buildComparativeWorkbook(run: RunRecord): Promise<Buffer> {
  const { default: ExcelJSRuntime } = await import("exceljs");
  const wb = new ExcelJSRuntime.Workbook();
  wb.creator = "Vendor Assistance";
  wb.created = new Date();

  const { result, rfq } = run;
  const suppliers = result.suppliers;
  const names = suppliers.map((s) => s.supplier);
  const totalCols = 4 + names.length * 2;

  // ---------- Sheet 1: Comparative Statement ----------
  const ws = wb.addWorksheet("Comparative Statement");

  ws.getCell(1, 1).value = "Vendor Assistance — Comparative Statement";
  ws.getCell(1, 1).font = { bold: true, size: 13, color: { argb: INK } };
  ws.mergeCells(1, 1, 1, totalCols);

  ws.getCell(2, 1).value =
    `${rfq.parsed.rfq_ref} · ${rfq.parsed.buyer} · Currency: ${result.currency} · ${names.length} quotes · Run ${run.run_id}`;
  ws.getCell(2, 1).font = { size: 10, color: { argb: MUTED } };
  ws.mergeCells(2, 1, 2, totalCols);

  // Header rows (rows 4 and 5)
  const hRow1 = 4;
  const hRow2 = 5;
  const fixedHeaders = ["S.No", "Item", "Unit", "Qty"];
  fixedHeaders.forEach((label, idx) => {
    const col = idx + 1;
    const cell = ws.getCell(hRow1, col);
    cell.value = label;
    ws.mergeCells(hRow1, col, hRow2, col);
    cell.alignment = {
      vertical: "middle",
      horizontal: col === 4 ? "right" : "left",
    };
  });

  names.forEach((name, idx) => {
    const colStart = 5 + idx * 2;
    ws.getCell(hRow1, colStart).value = name;
    ws.mergeCells(hRow1, colStart, hRow1, colStart + 1);
    ws.getCell(hRow1, colStart).alignment = {
      vertical: "middle",
      horizontal: "center",
    };

    const rateHeader = ws.getCell(hRow2, colStart);
    rateHeader.value = "Rate";
    rateHeader.alignment = { vertical: "middle", horizontal: "right" };

    const amtHeader = ws.getCell(hRow2, colStart + 1);
    amtHeader.value = "Amount";
    amtHeader.alignment = { vertical: "middle", horizontal: "right" };
  });

  for (let r = hRow1; r <= hRow2; r++) {
    for (let c = 1; c <= totalCols; c++) {
      const cell = ws.getCell(r, c);
      cell.font = { bold: true, size: 10, color: { argb: INK } };
      cell.fill = {
        type: "pattern",
        pattern: "solid",
        fgColor: { argb: HEADER_FILL },
      };
      cell.border = thinBorder;
    }
  }

  // Item rows (copy values directly from run.result)
  let currentRow = 6;
  for (const row of result.rows) {
    const r = ws.getRow(currentRow);
    r.getCell(1).value = row.item_no;
    r.getCell(2).value = row.description;
    r.getCell(3).value = row.unit;
    r.getCell(4).value = row.quantity;
    r.getCell(4).numFmt = "#,##0.##";
    r.getCell(4).alignment = { horizontal: "right" };

    names.forEach((name, idx) => {
      const colStart = 5 + idx * 2;
      const cellData = row.cells[name];
      const rateCell = r.getCell(colStart);
      const amtCell = r.getCell(colStart + 1);

      if (cellData?.unit_price != null) {
        rateCell.value = cellData.unit_price;
        rateCell.numFmt = "#,##0.##";
      } else {
        rateCell.value = "—";
      }
      rateCell.alignment = { horizontal: "right" };

      if (cellData?.is_lowest) {
        rateCell.fill = {
          type: "pattern",
          pattern: "solid",
          fgColor: { argb: LOW_FILL },
        };
        rateCell.font = { bold: true, size: 10, color: { argb: LOW_INK } };
      } else {
        rateCell.font = { size: 10, color: { argb: INK } };
      }

      if (cellData?.amount != null) {
        amtCell.value = cellData.amount;
        amtCell.numFmt = "#,##0.##";
      } else {
        amtCell.value = "—";
      }
      amtCell.alignment = { horizontal: "right" };
      amtCell.font = { size: 10, color: { argb: INK } };
    });

    for (let c = 1; c <= totalCols; c++) {
      const cell = r.getCell(c);
      cell.border = thinBorder;
      if (c <= 4) {
        cell.font = { size: 10, color: { argb: INK } };
      }
    }
    currentRow += 1;
  }

  // Summary rows (matching screen)
  const addSummaryRow = (
    label: string,
    getValue: (s: (typeof suppliers)[number]) => string | number,
    opts?: {
      isNumber?: boolean;
      bold?: boolean;
      styleResult?: boolean;
    },
  ) => {
    const r = ws.getRow(currentRow);
    const labelCell = r.getCell(1);
    labelCell.value = label;
    ws.mergeCells(currentRow, 1, currentRow, 4);
    labelCell.font = { bold: true, size: 10, color: { argb: INK } };
    labelCell.fill = {
      type: "pattern",
      pattern: "solid",
      fgColor: { argb: HEADER_FILL },
    };

    suppliers.forEach((s, idx) => {
      const colStart = 5 + idx * 2;
      ws.mergeCells(currentRow, colStart, currentRow, colStart + 1);
      const valCell = r.getCell(colStart);
      const val = getValue(s);
      valCell.value = val;
      valCell.alignment = { horizontal: "right", vertical: "middle" };

      if (opts?.isNumber && typeof val === "number") {
        valCell.numFmt = "#,##0.##";
      }

      if (opts?.styleResult) {
        valCell.fill = {
          type: "pattern",
          pattern: "solid",
          fgColor: { argb: s.eligible ? LOW_FILL : BLOCK_FILL },
        };
        valCell.font = {
          bold: true,
          size: 10,
          color: { argb: s.eligible ? LOW_INK : BLOCK_INK },
        };
      } else {
        valCell.font = {
          bold: Boolean(opts?.bold),
          size: 10,
          color: { argb: INK },
        };
      }
    });

    for (let c = 1; c <= totalCols; c++) {
      r.getCell(c).border = thinBorder;
    }
    currentRow += 1;
  };

  addSummaryRow("Total (recomputed)", (s) => s.recomputed_total, {
    isNumber: true,
    bold: true,
  });
  addSummaryRow(
    "Total (as quoted)",
    (s) => (s.stated_total != null ? s.stated_total : "—"),
    { isNumber: true },
  );
  addSummaryRow("Payment terms", (s) => s.payment_terms || "—");
  addSummaryRow("Delivery", (s) => s.delivery_terms || "—");
  addSummaryRow("Validity", (s) => s.validity || "—");
  addSummaryRow(
    "Result",
    (s) => (s.eligible ? `Rank ${s.rank}` : "Not eligible"),
    { styleResult: true },
  );

  // Column widths
  ws.getColumn(1).width = 7;
  ws.getColumn(2).width = 42;
  ws.getColumn(3).width = 14;
  ws.getColumn(4).width = 10;
  names.forEach((_, idx) => {
    const colStart = 5 + idx * 2;
    ws.getColumn(colStart).width = 15;
    ws.getColumn(colStart + 1).width = 16;
  });

  // ---------- Sheet 2: Flags ----------
  const fsSheet = wb.addWorksheet("Flags");
  fsSheet.getCell(1, 1).value =
    `Audit Flags — ${rfq.parsed.rfq_ref} (${result.flags.length})`;
  fsSheet.getCell(1, 1).font = { bold: true, size: 12, color: { argb: INK } };
  fsSheet.mergeCells(1, 1, 1, 6);

  const flagHeaders = [
    "Supplier",
    "Severity",
    "Code",
    "Item No",
    "Field",
    "Message",
  ];
  const fHeaderRow = fsSheet.getRow(3);
  flagHeaders.forEach((h, i) => {
    const c = fHeaderRow.getCell(i + 1);
    c.value = h;
    c.font = { bold: true, size: 10, color: { argb: INK } };
    c.fill = {
      type: "pattern",
      pattern: "solid",
      fgColor: { argb: HEADER_FILL },
    };
    c.border = thinBorder;
  });

  if (result.flags.length === 0) {
    const r = fsSheet.getRow(4);
    r.getCell(1).value = "No issues found.";
    r.getCell(1).font = { size: 10, color: { argb: MUTED } };
  } else {
    result.flags.forEach((f, idx) => {
      const r = fsSheet.getRow(4 + idx);
      r.getCell(1).value = f.supplier;
      r.getCell(2).value = f.severity;
      r.getCell(3).value = f.code;
      r.getCell(4).value = f.item_no != null ? f.item_no : "—";
      r.getCell(5).value = f.field || "—";
      r.getCell(6).value = f.message;

      for (let col = 1; col <= 6; col++) {
        const cell = r.getCell(col);
        cell.border = thinBorder;
        cell.font = { size: 10, color: { argb: INK } };
      }

      const sevCell = r.getCell(2);
      const isBlocking = f.severity === "blocking";
      sevCell.fill = {
        type: "pattern",
        pattern: "solid",
        fgColor: { argb: isBlocking ? BLOCK_FILL : WARN_FILL },
      };
      sevCell.font = {
        bold: true,
        size: 10,
        color: { argb: isBlocking ? BLOCK_INK : WARN_INK },
      };
    });
  }

  fsSheet.getColumn(1).width = 28;
  fsSheet.getColumn(2).width = 12;
  fsSheet.getColumn(3).width = 24;
  fsSheet.getColumn(4).width = 10;
  fsSheet.getColumn(5).width = 16;
  fsSheet.getColumn(6).width = 56;

  const buf = await wb.xlsx.writeBuffer();
  return Buffer.from(buf);
}
