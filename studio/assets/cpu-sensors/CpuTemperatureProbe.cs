using System;
using System.Globalization;
using LibreHardwareMonitor.Hardware;

public static class CpuTemperatureProbe
{
    public static int Main()
    {
        var computer = new Computer { IsCpuEnabled = true };
        try
        {
            computer.Open();
            float best = 0;
            foreach (var cpu in computer.Hardware)
            {
                if (cpu.HardwareType != HardwareType.Cpu)
                    continue;
                cpu.Update();
                foreach (var sensor in cpu.Sensors)
                {
                    if (sensor.SensorType != SensorType.Temperature || !sensor.Value.HasValue)
                        continue;
                    string name = sensor.Name.ToLowerInvariant();
                    if (name != "cpu package" && name != "core (tctl/tdie)" &&
                        name != "cpu die (average)" && name != "cpu (tctl/tdie)" &&
                        name != "cpu (tdie)" && name != "core max" && name != "cpu core")
                        continue;
                    float value = sensor.Value.Value;
                    if (value > best && value <= 150)
                        best = value;
                }
            }
            if (best <= 0)
                return 2;
            Console.WriteLine(best.ToString("0.0", CultureInfo.InvariantCulture));
            return 0;
        }
        catch (Exception error)
        {
            Console.Error.WriteLine(error.Message);
            return 1;
        }
        finally
        {
            computer.Close();
        }
    }
}
