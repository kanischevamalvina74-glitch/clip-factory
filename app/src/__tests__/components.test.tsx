import { act, cleanup, fireEvent, render, renderHook, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { Seg, Slider, Toggle } from "../pages/studio/shared";
import { Toggle as CharToggle, useDebounced } from "../pages/character/shared";

afterEach(cleanup);

describe("Монтаж: Slider", () => {
  it("значение уходит наверх только когда отпустили ползунок", () => {
    const onChange = vi.fn();
    render(<Slider label="Громкость" value={50} min={0} max={100} step={1} fmt={(v) => `${v}%`} onChange={onChange} />);
    const input = screen.getByLabelText("Громкость") as HTMLInputElement;
    fireEvent.change(input, { target: { value: "70" } });
    expect(screen.getByText("70%")).toBeTruthy();
    expect(onChange).not.toHaveBeenCalled();
    fireEvent.pointerUp(input);
    expect(onChange).toHaveBeenCalledWith(70);
  });

  it("без изменения ничего не отправляет", () => {
    const onChange = vi.fn();
    render(<Slider label="Сила" value={5} min={0} max={10} step={1} fmt={String} onChange={onChange} />);
    fireEvent.blur(screen.getByLabelText("Сила"));
    expect(onChange).not.toHaveBeenCalled();
  });
});

describe("Монтаж: Toggle и Seg", () => {
  it("Toggle переключает", () => {
    const onChange = vi.fn();
    render(<Toggle on={false} onChange={onChange} label="Субтитры" />);
    fireEvent.click(screen.getByRole("switch", { name: "Субтитры" }));
    expect(onChange).toHaveBeenCalledWith(true);
  });

  it("Seg выбирает вариант", () => {
    const onChange = vi.fn();
    render(
      <Seg
        value="beat"
        options={[
          ["half", "половине"],
          ["beat", "доле"],
        ]}
        onChange={onChange}
      />,
    );
    fireEvent.click(screen.getByText("половине"));
    expect(onChange).toHaveBeenCalledWith("half");
  });
});

describe("Персонаж: Toggle и useDebounced", () => {
  it("Toggle показывает состояние и переключает", () => {
    const onChange = vi.fn();
    render(<CharToggle label="Тень" on={true} onChange={onChange} />);
    const sw = screen.getByRole("switch", { name: "Тень" });
    expect(sw.getAttribute("aria-checked")).toBe("true");
    fireEvent.click(sw);
    expect(onChange).toHaveBeenCalledWith(false);
  });

  it("useDebounced отдаёт значение после паузы", () => {
    vi.useFakeTimers();
    const { result, rerender } = renderHook(({ v }) => useDebounced(v, 300), { initialProps: { v: "a" } });
    rerender({ v: "b" });
    expect(result.current).toBe("a");
    act(() => vi.advanceTimersByTime(299));
    expect(result.current).toBe("a");
    act(() => vi.advanceTimersByTime(1));
    expect(result.current).toBe("b");
    vi.useRealTimers();
  });
});
