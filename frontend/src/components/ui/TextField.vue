<script setup>
// 라벨이 항상 input 과 연결된다. type="date"/"time"/"search" 등은 attrs 로 그대로 넘어간다.
defineOptions({ inheritAttrs: false })
defineProps({
  modelValue: { type: [String, Number], default: '' },
  label: { type: String, required: true },
  hint: { type: String, default: '' },
  error: { type: String, default: '' },
})
defineEmits(['update:modelValue'])

const id = `f-${Math.random().toString(36).slice(2, 8)}`
</script>

<template>
  <div class="tf">
    <label :for="id" class="tf__label">{{ label }}</label>
    <input
      :id="id"
      class="tf__input"
      v-bind="$attrs"
      :value="modelValue"
      :aria-invalid="!!error"
      :aria-describedby="hint || error ? `${id}-msg` : undefined"
      @input="$emit('update:modelValue', $event.target.value)"
    />
    <p v-if="error || hint" :id="`${id}-msg`" class="tf__msg" :class="{ 'tf__msg--err': error }">{{ error || hint }}</p>
  </div>
</template>

<style scoped>
.tf { display: flex; flex-direction: column; gap: 6px; min-width: 0; }
.tf__label {
  font-family: var(--font-mono);
  font-size: 11px;
  letter-spacing: 0.12em;
  text-transform: uppercase;
  color: var(--text-dim);
}
.tf__input {
  min-height: 42px;
  padding: 0 var(--s3);
  border: 1px solid var(--line);
  border-radius: var(--radius-sm);
  background: color-mix(in srgb, var(--void) 70%, var(--navy));
  color: var(--text);
  font: inherit;
  color-scheme: dark;
  transition: border-color var(--dur) var(--ease), box-shadow var(--dur) var(--ease);
}
.tf__input::placeholder { color: var(--text-faint); }
.tf__input:hover { border-color: var(--line-strong); }
.tf__input:focus-visible {
  outline: none;
  border-color: var(--cyan);
  box-shadow: 0 0 0 3px color-mix(in srgb, var(--cyan) 25%, transparent);
}
.tf__input[aria-invalid='true'] { border-color: var(--danger); }
.tf__msg { font-size: 12px; color: var(--text-faint); }
.tf__msg--err { color: var(--danger); }
</style>
