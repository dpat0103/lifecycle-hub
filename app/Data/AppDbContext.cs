using Microsoft.EntityFrameworkCore;
using Microsoft.EntityFrameworkCore.Storage.ValueConversion;

namespace LifecycleHub.DownstreamApp.Data;

/// <summary>
/// EF Core mapping of the app database. The schema itself is owned by the SQL
/// scripts in db/app (ADR 0010), so this class only describes existing tables and
/// is never used to create or migrate them.
/// </summary>
// The primary constructor "(DbContextOptions<AppDbContext> options)" passes the
// options that dependency injection supplies straight to the base DbContext.
public sealed class AppDbContext(DbContextOptions<AppDbContext> options) : DbContext(options)
{
    public DbSet<AppUser> Users => Set<AppUser>();

    public DbSet<UserRole> UserRoles => Set<UserRole>();

    protected override void ConfigureConventions(ModelConfigurationBuilder configurationBuilder)
    {
        // SQL Server datetime2 carries no time zone, so EF reads values back as
        // "Unspecified". Everything is stored in UTC, so mark it as UTC on read.
        configurationBuilder.Properties<DateTime>().HaveConversion<UtcDateTimeConverter>().HavePrecision(3);
    }

    protected override void OnModelCreating(ModelBuilder modelBuilder)
    {
        modelBuilder.Entity<AppUser>(user =>
        {
            user.ToTable("users", table => table.IsTemporal(temporal =>
            {
                temporal.HasPeriodStart("ValidFrom").HasColumnName("valid_from");
                temporal.HasPeriodEnd("ValidTo").HasColumnName("valid_to");
                temporal.UseHistoryTable("users_history");
            }));
            user.HasKey(u => u.Id);
            user.Property(u => u.Id).HasColumnName("id");
            user.Property(u => u.ExternalId).HasColumnName("external_id").HasMaxLength(100);
            user.Property(u => u.UserName).HasColumnName("user_name").HasMaxLength(256);
            user.Property(u => u.DisplayName).HasColumnName("display_name").HasMaxLength(256);
            user.Property(u => u.GivenName).HasColumnName("given_name").HasMaxLength(100);
            user.Property(u => u.FamilyName).HasColumnName("family_name").HasMaxLength(100);
            user.Property(u => u.Email).HasColumnName("email").HasMaxLength(256);
            user.Property(u => u.Active).HasColumnName("active");
            user.Property(u => u.CreatedAt).HasColumnName("created_at");
            user.Property(u => u.UpdatedAt).HasColumnName("updated_at");
            user.HasIndex(u => u.UserName).IsUnique();
            user.HasMany(u => u.Roles).WithOne().HasForeignKey(r => r.UserId);
        });

        modelBuilder.Entity<UserRole>(role =>
        {
            role.ToTable("user_roles", table => table.IsTemporal(temporal =>
            {
                temporal.HasPeriodStart("ValidFrom").HasColumnName("valid_from");
                temporal.HasPeriodEnd("ValidTo").HasColumnName("valid_to");
                temporal.UseHistoryTable("user_roles_history");
            }));
            role.HasKey(r => new { r.UserId, r.RoleName });
            role.Property(r => r.UserId).HasColumnName("user_id");
            role.Property(r => r.RoleName).HasColumnName("role_name").HasMaxLength(100);
            role.Property(r => r.GrantedAt).HasColumnName("granted_at");
        });
    }
}

/// <summary>Stores DateTime values as UTC and marks them as UTC when read back.</summary>
internal sealed class UtcDateTimeConverter() : ValueConverter<DateTime, DateTime>(
    // Unspecified values are already UTC by convention; converting them would
    // wrongly apply the machine's local offset.
    value => value.Kind == DateTimeKind.Local ? value.ToUniversalTime() : value,
    value => DateTime.SpecifyKind(value, DateTimeKind.Utc));
