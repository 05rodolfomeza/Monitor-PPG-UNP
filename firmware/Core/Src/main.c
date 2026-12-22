/**
  * @file    main.c
  * @brief   Monitor PPG - NUCLEO-G474RE (ADC1 PA0 -> LPUART1 115200 bps)
  */
#include "main.h"
#include "stm32g4xx_nucleo.h"
#include <stdio.h>
#include <stdint.h>
#include <string.h>

/* ============================================================================
   CONFIGURACION GENERAL
   ============================================================================ */
#define SAMPLE_DELAY_MS         10U        /* ~100 Hz */
#define BASELINE_ALPHA          0.015f
#define SIGNAL_ALPHA            0.35f
#define MA_WINDOW_SIZE          4U

#define MIN_DYNAMIC_THRESHOLD   1.5f
#define AMP_DECAY_ALPHA         0.008f
#define HYSTERESIS_RATIO        0.25f

#define REFRACTORY_TIME         300U       /* ms */
#define MIN_INTERVAL            300U       /* 200 BPM max */
#define MAX_INTERVAL            1500U      /* 40 BPM min */
#define MIN_BPM                 40.0f
#define MAX_BPM                 200.0f
#define SIGNAL_TIMEOUT          4000U      /* ms sin pulso -> reinicia BPM */
#define INTERVAL_BUFFER_SIZE    4U

/* ============================================================================
   VARIABLES GLOBALES
   ============================================================================ */
ADC_HandleTypeDef hadc1;
DMA_HandleTypeDef hdma_adc1;
DAC_HandleTypeDef hdac1;
static volatile uint8_t synth_ready = 0U;
static volatile uint16_t synth_code = 2048U;
static uint16_t synth_index = 0U;
COM_InitTypeDef BspCOMInit = {
    .BaudRate = 115200, .WordLength = COM_WORDLENGTH_8B,
    .StopBits = COM_STOPBITS_1, .Parity = COM_PARITY_NONE, .HwFlowCtl = COM_HWCONTROL_NONE
};

static float baseline = 0.0f, filtered_ppg = 0.0f, bpm = 0.0f;
static float signal_max = 4.0f, signal_min = -4.0f;
static float ma_buffer[MA_WINDOW_SIZE] = {0.0f};
static uint8_t ma_index = 0U, ma_count = 0U, peak_armed = 1U;
static uint32_t last_peak_time = 0U;
static uint32_t interval_buffer[INTERVAL_BUFFER_SIZE] = {0U};
static uint8_t interval_count = 0U, interval_index = 0U;

static const uint16_t synth_table[1000] = {
2048,2048,2048,2048,2048,2048,2048,2049,2049,2049,2049,2049,2049,2049,2049,2049,2049,2049,2049,2049,2050,2050,2050,2050,2050,2050,2050,2050,2050,2050,2050,2050,2050,2050,2051,2051,2051,2051,2051,2051,2051,2051,2051,2051,2051,2051,2051,2051,2052,2052,2052,2052,2052,2052,2052,2052,2052,2052,2052,2052,2052,2052,2053,2053,2053,2053,2053,2053,2053,2053,2053,2053,2053,2053,2053,2053,2054,2054,2054,2054,2054,2054,2054,2054,2054,2054,2054,2054,2054,2054,2054,2054,2055,2055,2055,2055,2055,2055,2055,2055,2055,2055,2055,2055,2055,2055,2055,2055,2056,2056,2056,2056,2056,2056,2056,2056,2056,2056,2056,2056,2056,2056,2056,2056,2056,2056,2057,2057,2057,2057,2057,2057,2057,2057,2057,2057,2057,2057,2057,2057,2057,2057,2057,2057,2057,2057,2058,2058,2058,2058,2058,2058,2058,2058,2058,2058,2058,2058,2058,2058,2058,2058,2058,2058,2058,2058,2058,2058,2058,2058,2059,2059,2059,2059,2059,2059,2059,2059,2059,2059,2059,2059,2059,2059,2059,2059,2059,2059,2059,2059,2059,2059,2059,2059,2059,2059,2059,2059,2059,2059,2059,2059,2059,2059,2060,2060,2060,2060,2060,2060,2060,2060,2060,2060,2060,2060,2060,2060,2060,2060,2060,2060,2060,2060,2060,2060,2060,2060,2060,2060,2060,2060,2060,2060,2060,2060,2060,2060,2060,2060,2060,2060,2060,2060,2060,2060,2060,2060,2060,2060,2060,2060,2060,2060,2060,2060,2060,2060,2060,2060,2060,2060,2060,2060,2060,2060,2060,2060,2060,2060,2060,2060,2060,2060,2060,2060,2060,2060,2060,2060,2060,2060,2060,2060,2060,2060,2060,2060,2060,2060,2060,2060,2060,2060,2060,2060,2060,2059,2059,2059,2059,2059,2059,2059,2059,2059,2059,2059,2059,2059,2059,2059,2059,2059,2059,2059,2059,2059,2059,2059,2059,2059,2059,2059,2059,2059,2059,2059,2059,2059,2059,2058,2058,2058,2058,2058,2058,2058,2058,2058,2058,2058,2058,2058,2058,2058,2058,2058,2058,2058,2058,2058,2058,2058,2058,2057,2057,2057,2057,2057,2057,2057,2057,2057,2057,2057,2057,2057,2057,2057,2057,2057,2057,2057,2057,2056,2056,2056,2056,2056,2056,2056,2056,2056,2056,2056,2056,2056,2056,2056,2056,2056,2056,2055,2055,2055,2055,2055,2055,2055,2055,2055,2055,2055,2055,2055,2055,2055,2055,2054,2054,2054,2054,2054,2054,2054,2054,2054,2054,2054,2054,2054,2054,2054,2054,2053,2053,2053,2053,2053,2053,2053,2053,2053,2053,2053,2053,2053,2053,2052,2052,2052,2052,2052,2052,2052,2052,2052,2052,2052,2052,2052,2052,2051,2051,2051,2051,2051,2051,2051,2051,2051,2051,2051,2051,2051,2051,2050,2050,2050,2050,2050,2050,2050,2050,2050,2050,2050,2050,2050,2050,2049,2049,2049,2049,2049,2049,2049,2049,2049,2049,2049,2049,2049,2048,2048,2048,2048,2048,2048,2048,2048,2048,2048,2048,2048,2048,2047,2047,2047,2047,2047,2047,2047,2047,2047,2047,2047,2047,2047,2046,2046,2046,2046,2046,2046,2046,2046,2046,2046,2046,2046,2046,2046,2045,2045,2045,2045,2045,2045,2045,2045,2045,2045,2045,2045,2045,2045,2044,2044,2044,2044,2044,2044,2044,2044,2044,2044,2044,2044,2044,2044,2043,2043,2043,2043,2043,2043,2043,2043,2043,2043,2043,2043,2043,2043,2042,2042,2042,2042,2042,2042,2042,2042,2042,2042,2042,2042,2042,2042,2042,2042,2041,2041,2041,2041,2041,2041,2041,2041,2041,2041,2041,2041,2041,2041,2041,2041,2040,2040,2040,2040,2040,2040,2040,2040,2040,2040,2040,2040,2040,2040,2040,2040,2040,2040,2039,2039,2039,2039,2039,2039,2039,2039,2039,2039,2039,2039,2039,2039,2039,2039,2039,2039,2039,2039,2038,2038,2038,2038,2038,2038,2038,2038,2038,2038,2038,2038,2038,2038,2038,2038,2038,2038,2038,2038,2038,2038,2038,2038,2037,2037,2037,2037,2037,2037,2037,2037,2037,2037,2037,2037,2037,2037,2037,2037,2037,2037,2037,2037,2037,2037,2037,2037,2037,2037,2037,2037,2037,2037,2037,2037,2037,2037,2036,2036,2036,2036,2036,2036,2036,2036,2036,2036,2036,2036,2036,2036,2036,2036,2036,2036,2036,2036,2036,2036,2036,2036,2036,2036,2036,2036,2036,2036,2036,2036,2036,2036,2036,2036,2036,2036,2036,2036,2036,2036,2036,2036,2036,2036,2036,2036,2036,2036,2036,2036,2036,2036,2036,2036,2036,2036,2036,2036,2036,2036,2036,2036,2036,2036,2036,2036,2036,2036,2036,2036,2036,2036,2036,2036,2036,2036,2036,2036,2036,2036,2036,2036,2036,2036,2036,2036,2036,2036,2036,2036,2036,2037,2037,2037,2037,2037,2037,2037,2037,2037,2037,2037,2037,2037,2037,2037,2037,2037,2037,2037,2037,2037,2037,2037,2037,2037,2037,2037,2037,2037,2037,2037,2037,2037,2037,2038,2038,2038,2038,2038,2038,2038,2038,2038,2038,2038,2038,2038,2038,2038,2038,2038,2038,2038,2038,2038,2038,2038,2038,2039,2039,2039,2039,2039,2039,2039,2039,2039,2039,2039,2039,2039,2039,2039,2039,2039,2039,2039,2039,2040,2040,2040,2040,2040,2040,2040,2040,2040,2040,2040,2040,2040,2040,2040,2040,2040,2040,2041,2041,2041,2041,2041,2041,2041,2041,2041,2041,2041,2041,2041,2041,2041,2041,2042,2042,2042,2042,2042,2042,2042,2042,2042,2042,2042,2042,2042,2042,2042,2042,2043,2043,2043,2043,2043,2043,2043,2043,2043,2043,2043,2043,2043,2043,2044,2044,2044,2044,2044,2044,2044,2044,2044,2044,2044,2044,2044,2044,2045,2045,2045,2045,2045,2045,2045,2045,2045,2045,2045,2045,2045,2045,2046,2046,2046,2046,2046,2046,2046,2046,2046,2046,2046,2046,2046,2046,2047,2047,2047,2047,2047,2047,2047,2047,2047,2047,2047,2047,2047,2048,2048,2048,2048,2048,2048
};

void SystemClock_Config(void);
static void Synth_Init(void);
static void MX_GPIO_Init(void);
static void MX_ADC1_Init(void);

/* ============================================================================
   LECTURA ADC Y PROCESAMIENTO PPG
   ============================================================================ */
static uint8_t ReadADC1(uint16_t *val)
{
    if (HAL_ADC_Start(&hadc1) != HAL_OK) return 0U;
    uint8_t ok = (HAL_ADC_PollForConversion(&hadc1, 10U) == HAL_OK);
    if (ok) *val = (uint16_t)HAL_ADC_GetValue(&hadc1);
    HAL_ADC_Stop(&hadc1);
    return ok;
}

static float MovingAverageFilter(float sample)
{
    ma_buffer[ma_index] = sample;
    ma_index = (ma_index + 1U) % MA_WINDOW_SIZE;
    if (ma_count < MA_WINDOW_SIZE) ma_count++;

    float sum = 0.0f;
    for (uint8_t i = 0U; i < ma_count; i++) sum += ma_buffer[i];
    return sum / (float)ma_count;
}

static void ResetBPM(void)
{
    bpm = 0.0f;
    interval_count = interval_index = 0U;
    memset(interval_buffer, 0, sizeof(interval_buffer));
}

static void AddInterval(uint32_t interval)
{
    interval_buffer[interval_index] = interval;
    interval_index = (interval_index + 1U) % INTERVAL_BUFFER_SIZE;
    if (interval_count < INTERVAL_BUFFER_SIZE) interval_count++;

    uint32_t sum = 0U;
    for (uint8_t i = 0U; i < interval_count; i++) sum += interval_buffer[i];
    if (sum > 0U) bpm = 60000.0f / ((float)sum / (float)interval_count);
}

static void ProcessPPG(uint16_t adc_val)
{
    float smooth_adc = MovingAverageFilter((float)adc_val);
    baseline += BASELINE_ALPHA * (smooth_adc - baseline);
    filtered_ppg += SIGNAL_ALPHA * ((smooth_adc - baseline) - filtered_ppg);

    signal_max -= AMP_DECAY_ALPHA * (signal_max - 2.0f);
    signal_min -= AMP_DECAY_ALPHA * (signal_min + 2.0f);
    if (filtered_ppg > signal_max) signal_max = filtered_ppg;
    if (filtered_ppg < signal_min) signal_min = filtered_ppg;

    float dyn_th = (signal_max - signal_min) * 0.30f;
    if (dyn_th < MIN_DYNAMIC_THRESHOLD) dyn_th = MIN_DYNAMIC_THRESHOLD;

    uint32_t now = HAL_GetTick();

    if ((filtered_ppg > dyn_th) && peak_armed)
    {
        peak_armed = 0U;
        if (last_peak_time == 0U)
        {
            last_peak_time = now;
        }
        else
        {
            uint32_t dt = now - last_peak_time;
            if (dt >= REFRACTORY_TIME)
            {
                last_peak_time = now;
                float new_bpm = 60000.0f / (float)dt;
                if (dt >= MIN_INTERVAL && dt <= MAX_INTERVAL && new_bpm >= MIN_BPM && new_bpm <= MAX_BPM)
                    AddInterval(dt);
                else if (dt > MAX_INTERVAL)
                    ResetBPM();
            }
        }
    }

    if (filtered_ppg < (dyn_th * HYSTERESIS_RATIO)) peak_armed = 1U;

    if (last_peak_time != 0U && (now - last_peak_time) > SIGNAL_TIMEOUT)
    {
        ResetBPM();
        last_peak_time = 0U;
        peak_armed = 1U;
        signal_max = 4.0f;
        signal_min = -4.0f;
    }
}

/* ============================================================================
   FUNCION PRINCIPAL
   ============================================================================ */
int main(void)
{
    HAL_Init();
    SystemClock_Config();
    MX_GPIO_Init();

    if (BSP_COM_Init(COM1, &BspCOMInit) != BSP_ERROR_NONE) Error_Handler();
    MX_ADC1_Init();
    if (HAL_ADCEx_Calibration_Start(&hadc1, ADC_SINGLE_ENDED) != HAL_OK) Error_Handler();

    Synth_Init();
    BSP_LED_Init(LED_GREEN);
    BSP_PB_Init(BUTTON_USER, BUTTON_MODE_EXTI);

    const char inicio[] = "\r\nPPG G474RE - DAC PA4 1Hz 60 ciclos/min; ADC PA0\r\n";
    HAL_UART_Transmit(&hcom_uart[COM1], (uint8_t *)inicio, sizeof(inicio) - 1U, COM_POLL_TIMEOUT);

    /* Inicializar linea base */
    uint32_t suma = 0U;
    uint16_t adc_val = 0U;
    for (uint8_t i = 0U; i < 50U; i++)
    {
        if (ReadADC1(&adc_val)) suma += adc_val;
        HAL_Delay(2U);
    }
    baseline = (float)(suma / 50U);

    char msg[128];
    uint32_t next_sample = HAL_GetTick();
    while (1)
    {
        uint32_t sample_ms = HAL_GetTick();
        if ((int32_t)(sample_ms - next_sample) < 0) continue;
        next_sample += SAMPLE_DELAY_MS;
        if ((int32_t)(sample_ms - next_sample) >= 0) next_sample = sample_ms + SAMPLE_DELAY_MS;
        if (!ReadADC1(&adc_val)) continue;
        ProcessPPG(adc_val);

        int filt_int = (int)(filtered_ppg + (filtered_ppg >= 0.0f ? 0.5f : -0.5f));
        unsigned int bpm_uint = (unsigned int)(bpm + 0.5f);
        int len = snprintf(msg, sizeof(msg), "T: %lu | ADC: %u | FILT: %d | BPM: %u | DAC: %u\r\n", (unsigned long)sample_ms, adc_val, filt_int, bpm_uint, synth_code);

        if (len > 0 && len < (int)sizeof(msg))
            HAL_UART_Transmit(&hcom_uart[COM1], (uint8_t *)msg, (uint16_t)len, COM_POLL_TIMEOUT);

        bpm_uint > 0U ? BSP_LED_On(LED_GREEN) : BSP_LED_Off(LED_GREEN);

    }
}

/* ============================================================================
   PERIFERICOS Y RELOJ (170 MHz)
   ============================================================================ */
static void MX_GPIO_Init(void)
{
    __HAL_RCC_GPIOA_CLK_ENABLE();
    __HAL_RCC_GPIOB_CLK_ENABLE();
    __HAL_RCC_GPIOC_CLK_ENABLE();
    __HAL_RCC_GPIOF_CLK_ENABLE();

    GPIO_InitTypeDef GPIO_InitStruct = { .Pin = GPIO_PIN_0, .Mode = GPIO_MODE_ANALOG, .Pull = GPIO_NOPULL };
    HAL_GPIO_Init(GPIOA, &GPIO_InitStruct);
}

static void MX_ADC1_Init(void)
{
    __HAL_RCC_ADC12_CLK_ENABLE();

    hadc1.Instance = ADC1;
    hadc1.Init = (ADC_InitTypeDef){
        .ClockPrescaler = ADC_CLOCK_SYNC_PCLK_DIV4, .Resolution = ADC_RESOLUTION_12B,
        .DataAlign = ADC_DATAALIGN_RIGHT, .ScanConvMode = ADC_SCAN_DISABLE,
        .EOCSelection = ADC_EOC_SINGLE_CONV, .LowPowerAutoWait = DISABLE,
        .ContinuousConvMode = DISABLE, .NbrOfConversion = 1,
        .DiscontinuousConvMode = DISABLE, .ExternalTrigConv = ADC_SOFTWARE_START,
        .ExternalTrigConvEdge = ADC_EXTERNALTRIGCONVEDGE_NONE, .DMAContinuousRequests = DISABLE,
        .Overrun = ADC_OVR_DATA_PRESERVED, .OversamplingMode = DISABLE
    };
    if (HAL_ADC_Init(&hadc1) != HAL_OK) Error_Handler();

    ADC_ChannelConfTypeDef sConfig = {
        .Channel = ADC_CHANNEL_1, .Rank = ADC_REGULAR_RANK_1,
        .SamplingTime = ADC_SAMPLETIME_47CYCLES_5, .SingleDiff = ADC_SINGLE_ENDED,
        .OffsetNumber = ADC_OFFSET_NONE, .Offset = 0
    };
    if (HAL_ADC_ConfigChannel(&hadc1, &sConfig) != HAL_OK) Error_Handler();
}

void SystemClock_Config(void)
{
    HAL_PWREx_ControlVoltageScaling(PWR_REGULATOR_VOLTAGE_SCALE1_BOOST);

    RCC_OscInitTypeDef osc = {
        .OscillatorType = RCC_OSCILLATORTYPE_HSI, .HSIState = RCC_HSI_ON,
        .HSICalibrationValue = RCC_HSICALIBRATION_DEFAULT,
        .PLL = {
            .PLLState = RCC_PLL_ON, .PLLSource = RCC_PLLSOURCE_HSI,
            .PLLM = RCC_PLLM_DIV4, .PLLN = 85,
            .PLLP = RCC_PLLP_DIV2, .PLLQ = RCC_PLLQ_DIV2, .PLLR = RCC_PLLR_DIV2
        }
    };
    if (HAL_RCC_OscConfig(&osc) != HAL_OK) Error_Handler();

    RCC_ClkInitTypeDef clk = {
        .ClockType = RCC_CLOCKTYPE_HCLK | RCC_CLOCKTYPE_SYSCLK | RCC_CLOCKTYPE_PCLK1 | RCC_CLOCKTYPE_PCLK2,
        .SYSCLKSource = RCC_SYSCLKSOURCE_PLLCLK, .AHBCLKDivider = RCC_SYSCLK_DIV1,
        .APB1CLKDivider = RCC_HCLK_DIV1, .APB2CLKDivider = RCC_HCLK_DIV1
    };
    if (HAL_RCC_ClockConfig(&clk, FLASH_LATENCY_4) != HAL_OK) Error_Handler();
}

/* PA4/A2: DAC1_OUT1. 1000 updates/s, one table cycle/s.
 * 2048 +/-12 counts: approximately 1.65 V +/-9.67 mV at VDDA=3.3 V.
 * Updated from SysTick, independently of blocking serial transmission.
 */
static void Synth_Init(void)
{
    __HAL_RCC_DAC1_CLK_ENABLE();
    GPIO_InitTypeDef gpio = {0};
    gpio.Pin = GPIO_PIN_4;
    gpio.Mode = GPIO_MODE_ANALOG;
    gpio.Pull = GPIO_NOPULL;
    HAL_GPIO_Init(GPIOA, &gpio);
    hdac1.Instance = DAC1;
    if (HAL_DAC_Init(&hdac1) != HAL_OK) Error_Handler();
    DAC_ChannelConfTypeDef cfg = {0};
    cfg.DAC_HighFrequency = DAC_HIGH_FREQUENCY_INTERFACE_MODE_AUTOMATIC;
    cfg.DAC_SampleAndHold = DAC_SAMPLEANDHOLD_DISABLE;
    cfg.DAC_Trigger = DAC_TRIGGER_NONE;
    cfg.DAC_Trigger2 = DAC_TRIGGER_NONE;
    cfg.DAC_OutputBuffer = DAC_OUTPUTBUFFER_ENABLE;
    cfg.DAC_ConnectOnChipPeripheral = DAC_CHIPCONNECT_EXTERNAL;
    cfg.DAC_UserTrimming = DAC_TRIMMING_FACTORY;
    if (HAL_DAC_ConfigChannel(&hdac1, &cfg, DAC_CHANNEL_1) != HAL_OK) Error_Handler();
    if (HAL_DAC_SetValue(&hdac1, DAC_CHANNEL_1, DAC_ALIGN_12B_R, 2048) != HAL_OK) Error_Handler();
    if (HAL_DAC_Start(&hdac1, DAC_CHANNEL_1) != HAL_OK) Error_Handler();
    synth_ready = 1U;
}

void PPG_SynthTick(void)
{
    if (!synth_ready) return;
    synth_code = synth_table[synth_index];
    DAC1->DHR12R1 = synth_code;
    if (++synth_index >= 1000U) synth_index = 0U;
}

void Error_Handler(void)
{
    __disable_irq();
    while (1) {}
}

#ifdef USE_FULL_ASSERT
void assert_failed(uint8_t *file, uint32_t line) { (void)file; (void)line; }
#endif
