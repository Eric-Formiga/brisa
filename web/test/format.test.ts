import assert from "node:assert/strict";
import { test } from "node:test";
import { formatUsd, plural } from "../src/lib/format";

// O Intl separa "US$" do número com um espaço não separável; normaliza para comparar.
const usd = (value: number) => formatUsd(value).replace(/\s/g, " ");

test("valores muito pequenos não viram US$ 0,00", () => {
  assert.equal(usd(0.0000782), "US$ 0,000078");
});

test("valores a partir de um centavo têm duas casas decimais", () => {
  assert.equal(usd(1.5), "US$ 1,50");
});

test("plural usa o singular para 1", () => {
  assert.equal(plural(1, "chamada", "chamadas"), "1 chamada");
});

test("plural usa o plural para 0 e para 2", () => {
  assert.equal(plural(0, "chamada", "chamadas"), "0 chamadas");
  assert.equal(plural(2, "chamada", "chamadas"), "2 chamadas");
});
